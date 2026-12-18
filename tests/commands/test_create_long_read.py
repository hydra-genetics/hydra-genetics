import json
import unittest
import os
import shutil
import tempfile
import pandas as pd
import pysam
from hydra_genetics.commands.create import CreateLongReadInputFiles, extract_bam_information


class TestCreateLongReadInputFiles(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.out_dir = tempfile.mkdtemp()

        # Paths to the test BAM files relative to this test file
        test_file_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.abspath(os.path.join(test_file_dir, "..", ".."))
        self.src_ont_bam_dir = os.path.join(repo_root, ".tests", "integration", "ont_bams")
        self.src_pacbio_bam_dir = os.path.join(repo_root, ".tests", "integration", "pacbio_bams")

        # Temporary directories for each test case
        self.ont_test_dir = os.path.join(self.test_dir, "ont")
        self.pacbio_test_dir = os.path.join(self.test_dir, "pacbio")
        os.makedirs(self.ont_test_dir)
        os.makedirs(self.pacbio_test_dir)

        # Copy ONT BAM files
        for file_name in ["test_ont_with_alias.bam", "test_ont_without_alias.bam"]:
            src_path = os.path.join(self.src_ont_bam_dir, file_name)
            if not os.path.exists(src_path):
                self.fail(f"Required ONT fixture missing: {src_path}")
            shutil.copy(src_path, self.ont_test_dir)

        # Copy PacBio BAM files
        for file_name in ["m84010_220919_232145_s1.hifi_reads.bam"]:
            src_path = os.path.join(self.src_pacbio_bam_dir, file_name)
            if not os.path.exists(src_path):
                self.fail(f"Required PacBio fixture missing: {src_path}")
            shutil.copy(src_path, self.pacbio_test_dir)

    def tearDown(self):
        shutil.rmtree(self.test_dir)
        shutil.rmtree(self.out_dir)

    def test_init_ont_bams(self):
        # Change working directory to out_dir to avoid polluting the workspace
        original_cwd = os.getcwd()
        os.chdir(self.out_dir)

        try:
            creator = CreateLongReadInputFiles(
                directory=[self.ont_test_dir],
                outdir=self.out_dir,
                platform="ONT"
            )
            creator.init()

            # Check if output files exist
            self.assertTrue(os.path.exists("samples.tsv"))
            self.assertTrue(os.path.exists("units.tsv"))

            # Validate contents of samples.tsv
            samples_df = pd.read_csv("samples.tsv", sep="\t")
            # Based on the BAM headers:
            # test_ont_with_alias.bam: al='sample1', SM='barcode01' -> sample_id='sample1'
            # test_ont_without_alias.bam: SM='barcode01', no al -> sample_id='barcode01'
            self.assertIn("sample1", samples_df["sample"].values)
            self.assertIn("barcode01", samples_df["sample"].values)

            # Validate contents of units.tsv
            units_df = pd.read_csv("units.tsv", sep="\t")
            self.assertEqual(len(units_df), 2)
            self.assertIn("ONT", units_df["platform"].values)
            self.assertIn("basecalling_model", units_df.columns)
            self.assertIn("run_id", units_df.columns)

        finally:
            os.chdir(original_cwd)

    def test_init_pacbio_bams_with_min_file_size(self):
        # Three distinct real samples/sizes: HG004 (120107 bytes), HG003 (132982 bytes), HG002 (149507 bytes)
        multi_sample_dir = os.path.join(self.test_dir, "pacbio_multi")
        os.makedirs(multi_sample_dir)
        for file_name in ["m84010_220919_232145_s1.hifi_reads.bam",   # HG004, 120107 bytes
                          "m84010_220919_235306_s2.hifi_reads.bam",   # HG003, 132982 bytes
                          "m84011_220902_175841_s1.hifi_reads.bam"]:  # HG002, 149507 bytes
            shutil.copy(os.path.join(self.src_pacbio_bam_dir, file_name), multi_sample_dir)

        original_cwd = os.getcwd()
        os.chdir(self.out_dir)
        try:
            creator = CreateLongReadInputFiles(
                directory=[multi_sample_dir],
                outdir=self.out_dir,
                platform="PACBIO",
                min_file_size=140000,  # excludes HG004 and HG003, keeps HG002
            )
            creator.init()

            samples_df = pd.read_csv("samples.tsv", sep="\t")
            self.assertEqual(sorted(samples_df["sample"].values), ["HG002"])

            units_df = pd.read_csv("units.tsv", sep="\t")
            self.assertEqual(len(units_df), 1)
            self.assertIn("HG002", units_df["sample"].values)

            self.assertTrue(os.path.exists("excluded_samples_mqc.tsv"))
            with open("excluded_samples_mqc.tsv") as fh:
                content = fh.read()
            self.assertIn("HG004", content)
            self.assertIn("HG003", content)
            self.assertNotIn("HG002\t", content)
        finally:
            os.chdir(original_cwd)

    def test_init_writes_files_to_outdir_not_cwd(self):
        multi_sample_dir = os.path.join(self.test_dir, "pacbio_multi_outdir")
        os.makedirs(multi_sample_dir)
        for file_name in ["m84010_220919_232145_s1.hifi_reads.bam",
                          "m84011_220902_175841_s1.hifi_reads.bam"]:
            shutil.copy(os.path.join(self.src_pacbio_bam_dir, file_name), multi_sample_dir)

        original_cwd = os.getcwd()
        cwd_dir = tempfile.mkdtemp()
        os.chdir(cwd_dir)
        try:
            creator = CreateLongReadInputFiles(
                directory=[multi_sample_dir], outdir=self.out_dir, platform="PACBIO", min_file_size=140000)
            creator.init()
        finally:
            os.chdir(original_cwd)
        try:
            for file_name in ["samples.tsv", "units.tsv", "excluded_samples_mqc.tsv"]:
                self.assertTrue(os.path.exists(os.path.join(self.out_dir, file_name)), file_name)
            self.assertEqual(os.listdir(cwd_dir), [])
        finally:
            shutil.rmtree(cwd_dir)

    def test_init_creates_missing_outdir(self):
        new_outdir = os.path.join(self.out_dir, "does", "not", "exist")
        creator = CreateLongReadInputFiles(
            directory=[self.pacbio_test_dir], outdir=new_outdir, platform="PACBIO", min_file_size=1)
        creator.init()
        for file_name in ["samples.tsv", "units.tsv", "excluded_samples_mqc.tsv"]:
            self.assertTrue(os.path.exists(os.path.join(new_outdir, file_name)), file_name)

    def test_init_existing_file_in_outdir_requires_force(self):
        kwargs = dict(directory=[self.pacbio_test_dir], outdir=self.out_dir, platform="PACBIO")
        CreateLongReadInputFiles(**kwargs).init()
        units_path = os.path.join(self.out_dir, "units.tsv")
        with open(units_path, "w") as fh:
            fh.write("sentinel")

        with self.assertRaises(SystemExit):
            CreateLongReadInputFiles(**kwargs).init()
        with open(units_path) as fh:
            self.assertEqual(fh.read(), "sentinel")

        CreateLongReadInputFiles(force=True, **kwargs).init()
        with open(units_path) as fh:
            self.assertNotEqual(fh.read(), "sentinel")

    def test_init_relative_directory_gives_absolute_paths_in_units(self):
        original_cwd = os.getcwd()
        os.chdir(self.test_dir)
        try:
            creator = CreateLongReadInputFiles(directory=["pacbio"], outdir=self.out_dir, platform="PACBIO")
            creator.init()
        finally:
            os.chdir(original_cwd)
        units_df = pd.read_csv(os.path.join(self.out_dir, "units.tsv"), sep="\t")
        for path in units_df["bam"]:
            self.assertTrue(os.path.isabs(path), path)
            self.assertTrue(os.path.isfile(path), path)

    def test_init_pacbio_bams_min_file_size_excludes_all(self):
        multi_sample_dir = os.path.join(self.test_dir, "pacbio_all_excluded")
        os.makedirs(multi_sample_dir)
        shutil.copy(
            os.path.join(self.src_pacbio_bam_dir, "m84010_220919_232145_s1.hifi_reads.bam"), multi_sample_dir)

        original_cwd = os.getcwd()
        os.chdir(self.out_dir)
        try:
            creator = CreateLongReadInputFiles(
                directory=[multi_sample_dir],
                outdir=self.out_dir,
                platform="PACBIO",
                min_file_size=999999999,
            )
            with self.assertRaises(SystemExit):
                creator.init()
            self.assertFalse(os.path.exists("samples.tsv"))
        finally:
            os.chdir(original_cwd)

    def test_init_pacbio_bams(self):
        # Change working directory to out_dir to avoid polluting the workspace
        original_cwd = os.getcwd()
        os.chdir(self.out_dir)

        try:
            creator = CreateLongReadInputFiles(
                directory=[self.pacbio_test_dir],
                outdir=self.out_dir,
                platform="PACBIO"
            )
            creator.init()

            # Check if output files exist
            self.assertTrue(os.path.exists("samples.tsv"))
            self.assertTrue(os.path.exists("units.tsv"))

            # Validate contents of samples.tsv
            samples_df = pd.read_csv("samples.tsv", sep="\t")
            # Based on the BAM header: SM='HG004'
            self.assertIn("HG004", samples_df["sample"].values)

            # Validate contents of units.tsv
            units_df = pd.read_csv("units.tsv", sep="\t")
            self.assertEqual(len(units_df), 1)
            self.assertIn("PACBIO", units_df["platform"].values)
            # PacBio/non-ONT shouldn't have ONT specific columns
            self.assertNotIn("basecalling_model", units_df.columns)
            self.assertNotIn("run_id", units_df.columns)

        finally:
            os.chdir(original_cwd)

    def _write_bam(self, read_group, name="test.bam"):
        """Write a one-read unmapped BAM whose header has the given read group (None for no RG line)."""
        path = os.path.join(self.test_dir, name)
        header = {"HD": {"VN": "1.6"}}
        if read_group is not None:
            header["RG"] = [read_group]
        with pysam.AlignmentFile(path, "wb", header=header) as bam:
            read = pysam.AlignedSegment()
            read.query_name = "read1"
            read.query_sequence = "ACGT"
            read.flag = 4
            bam.write(read)
        return path

    def test_extract_bam_information_missing_tags_give_clear_error(self):
        ont_ds = "runid=abc basecall_model=model1"
        cases = [
            ("no RG line", "ONT", None, "read group"),
            ("no PL", "ONT", {"ID": "x", "PU": "pu", "DS": ont_ds, "SM": "s"}, "PL"),
            ("no PU", "ONT", {"ID": "x", "PL": "ONT", "DS": ont_ds, "SM": "s"}, "PU"),
            ("ONT without DS", "ONT", {"ID": "x", "PL": "ONT", "PU": "pu", "SM": "s"}, "DS"),
            ("ONT DS without runid", "ONT", {"ID": "x", "PL": "ONT", "PU": "pu", "DS": "basecall_model=m", "SM": "s"}, "runid"),
            ("ONT DS runid without =", "ONT", {"ID": "x", "PL": "ONT", "PU": "pu", "DS": "basecall_model=m runid", "SM": "s"}, "runid"),
            ("ONT DS runid empty", "ONT", {"ID": "x", "PL": "ONT", "PU": "pu", "DS": "basecall_model=m runid=", "SM": "s"}, "runid"),
            ("ONT DS basecall_model without =", "ONT",
             {"ID": "x", "PL": "ONT", "PU": "pu", "DS": "basecall_model runid=abc", "SM": "s"}, "basecall_model"),
            ("ONT DS basecall_model empty", "ONT",
             {"ID": "x", "PL": "ONT", "PU": "pu", "DS": "basecall_model= runid=abc", "SM": "s"}, "basecall_model"),
            ("ONT without al, SM and LB", "ONT", {"ID": "x", "PL": "ONT", "PU": "pu", "DS": ont_ds}, "LB"),
            ("PACBIO without SM and LB", "PACBIO", {"ID": "x", "PL": "PACBIO", "PU": "pu"}, "LB"),
        ]
        for label, platform, read_group, expected in cases:
            with self.subTest(label):
                path = self._write_bam(read_group)
                with self.assertLogs("hydra_genetics.commands.create", level="ERROR") as logs:
                    with self.assertRaises(SystemExit):
                        extract_bam_information(path, platform=platform)
                self.assertIn(expected, logs.output[0])
                self.assertIn(path, logs.output[0])

    def test_extract_bam_information_pacbio_does_not_need_ds(self):
        path = self._write_bam({"ID": "x", "PL": "PACBIO", "PU": "pu1", "SM": "sample1"})
        rg_dict = extract_bam_information(path, platform="PACBIO")
        self.assertEqual(rg_dict["pu"], "pu1")
        self.assertEqual(rg_dict["sample"], "sample1")

    def test_extract_bam_information_bam_without_reads(self):
        path = os.path.join(self.test_dir, "empty.bam")
        header = {"HD": {"VN": "1.6"}, "RG": [{"ID": "x", "PL": "PACBIO", "PU": "pu1", "SM": "sample1"}]}
        pysam.AlignmentFile(path, "wb", header=header).close()
        with self.assertLogs("hydra_genetics.commands.create", level="WARNING") as logs:
            rg_dict = extract_bam_information(path, platform="PACBIO")
        self.assertEqual(rg_dict["methylation"], "No")
        self.assertIn(path, logs.output[0])

    def _data_json_args(self, samples, unit_columns):
        """Write --data-json/--data-columns files, return them as CreateLongReadInputFiles kwargs."""
        data_json = os.path.join(self.test_dir, "data.json")
        data_columns = os.path.join(self.test_dir, "columns.json")
        with open(data_json, "w") as fh:
            json.dump({"samples": {sample: {"settings": settings} for sample, settings in samples.items()}}, fh)
        with open(data_columns, "w") as fh:
            json.dump({"units": ["samples.{SAMPLE}.settings." + column for column in unit_columns]}, fh)
        return {"data_json": data_json, "data_columns": data_columns}

    def test_init_data_json_and_data_columns_must_be_given_together(self):
        both = self._data_json_args({"HG004": {"type": "T"}}, ["type:N"])
        for missing in ["data_json", "data_columns"]:
            with self.subTest(missing=missing):
                kwargs = {key: value for key, value in both.items() if key != missing}
                with self.assertLogs("hydra_genetics.commands.create", level="ERROR"):
                    with self.assertRaises(SystemExit) as cm:
                        CreateLongReadInputFiles(directory=[self.pacbio_test_dir], outdir=self.out_dir,
                                                 platform="PACBIO", **kwargs).init()
                self.assertNotEqual(cm.exception.code, 0)
                self.assertFalse(os.path.exists(os.path.join(self.out_dir, "samples.tsv")))

    def _init_logs(self, bam_dir):
        """Run init() on bam_dir and return every log line at INFO or above."""
        with self.assertLogs("hydra_genetics.commands.create", level="INFO") as logs:
            CreateLongReadInputFiles(directory=[bam_dir], outdir=self.out_dir, platform="PACBIO", force=True).init()
        return logs.output

    def test_init_warns_on_a_single_pair_of_bams_with_same_read_group(self):
        os.makedirs(os.path.join(self.test_dir, "dup_rg"))
        for name in ["a.bam", "b.bam"]:
            self._write_bam({"ID": "x", "PL": "PACBIO", "PU": "cell1", "SM": "S1"}, name=os.path.join("dup_rg", name))
        self.assertTrue(any("RG information is the same" in line for line in self._init_logs(
            os.path.join(self.test_dir, "dup_rg"))))

    def test_init_no_read_group_warning_for_distinct_bams(self):
        os.makedirs(os.path.join(self.test_dir, "distinct_rg"))
        for name, pu in [("a.bam", "cell1"), ("b.bam", "cell2")]:
            self._write_bam({"ID": "x", "PL": "PACBIO", "PU": pu, "SM": "S1"}, name=os.path.join("distinct_rg", name))
        self.assertFalse(any("RG information is the same" in line for line in self._init_logs(
            os.path.join(self.test_dir, "distinct_rg"))))

    def test_init_pacbio_data_json_units_columns(self):
        bam_dir = os.path.join(self.test_dir, "pacbio_data_json")
        os.makedirs(bam_dir)
        for file_name in ["m84010_220919_232145_s1.hifi_reads.bam",   # HG004
                          "m84010_220919_235306_s2.hifi_reads.bam",   # HG003
                          "m84011_220902_175841_s1.hifi_reads.bam"]:  # HG002
            shutil.copy(os.path.join(self.src_pacbio_bam_dir, file_name), bam_dir)
        # A second SMRT cell for HG002
        self._write_bam({"ID": "x", "PL": "PACBIO", "PU": "second_cell", "SM": "HG002"},
                        name=os.path.join("pacbio_data_json", "second_cell.bam"))
        samples = {"HG002": {"type": "T", "kit": "SPRQ", "adapter": "CCCC"},
                   "HG003": {"type": "N", "kit": "SPRQ"},
                   "HG004": {"type": "R"}}

        CreateLongReadInputFiles(directory=[bam_dir], outdir=self.out_dir, platform="PACBIO",
                                 **self._data_json_args(samples, ["type:N", "kit:NA", "adapter:AAAA"])).init()

        units_df = pd.read_csv(os.path.join(self.out_dir, "units.tsv"), sep="\t", keep_default_na=False)
        self.assertEqual(sorted(units_df["sample"]), ["HG002", "HG002", "HG003", "HG004"])
        self.assertEqual(list(units_df.columns)[-3:], ["bam", "adapter", "kit"])
        for _, row in units_df.iterrows():
            expected = samples[row["sample"]]
            self.assertEqual(row["type"], expected["type"])
            self.assertEqual(row["platform"], "PACBIO")
            self.assertEqual(row["kit"], expected.get("kit", "NA"))
            self.assertEqual(row["adapter"], expected.get("adapter", "AAAA"))

    def test_init_sample_missing_from_data_json(self):
        bam_dir = os.path.join(self.test_dir, "pacbio_missing")
        os.makedirs(bam_dir)
        for file_name in ["m84010_220919_232145_s1.hifi_reads.bam",   # HG004
                          "m84010_220919_235306_s2.hifi_reads.bam",   # HG003
                          "m84011_220902_175841_s1.hifi_reads.bam"]:  # HG002
            shutil.copy(os.path.join(self.src_pacbio_bam_dir, file_name), bam_dir)
        for name in ["samples.tsv", "units.tsv"]:
            with open(os.path.join(self.out_dir, name), "w") as fh:
                fh.write("old " + name)

        with self.assertLogs("hydra_genetics.commands.create", level="ERROR") as logs:
            with self.assertRaises(SystemExit) as cm:
                CreateLongReadInputFiles(directory=[bam_dir], outdir=self.out_dir, platform="PACBIO", force=True,
                                         min_file_size=1,
                                         **self._data_json_args({"HG003": {}}, ["type:N"])).init()
        self.assertNotEqual(cm.exception.code, 0)
        error = "\n".join(logs.output)
        self.assertIn("HG002", error)
        self.assertIn("HG004", error)
        for name in ["samples.tsv", "units.tsv"]:
            with open(os.path.join(self.out_dir, name)) as fh:
                self.assertEqual(fh.read(), "old " + name)
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "excluded_samples_mqc.tsv")))

    def test_init_empty_data_json(self):
        kwargs = self._data_json_args({}, ["type:N"])
        with open(kwargs["data_json"], "w") as fh:
            json.dump({}, fh)
        with self.assertLogs("hydra_genetics.commands.create", level="ERROR") as logs:
            with self.assertRaises(SystemExit):
                CreateLongReadInputFiles(directory=[self.pacbio_test_dir], outdir=self.out_dir, platform="PACBIO",
                                         **kwargs).init()
        self.assertTrue(any("HG004" in line for line in logs.output), logs.output)
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "units.tsv")))

    def test_init_existing_units_without_force_leaves_samples_untouched(self):
        units_path = os.path.join(self.out_dir, "units.tsv")
        with open(units_path, "w") as fh:
            fh.write("old units.tsv")
        with self.assertRaises(SystemExit):
            CreateLongReadInputFiles(directory=[self.pacbio_test_dir], outdir=self.out_dir, platform="PACBIO",
                                     min_file_size=1).init()
        with open(units_path) as fh:
            self.assertEqual(fh.read(), "old units.tsv")
        for name in ["samples.tsv", "excluded_samples_mqc.tsv"]:
            self.assertFalse(os.path.exists(os.path.join(self.out_dir, name)), name)

    def test_init_data_json_platform_must_match_bam(self):
        creator = CreateLongReadInputFiles(directory=[self.pacbio_test_dir], outdir=self.out_dir, platform="PACBIO",
                                           **self._data_json_args({"HG004": {"platform": "ONT"}}, ["platform:PACBIO"]))
        with self.assertRaises(SystemExit):
            creator.init()
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "units.tsv")))

    def test_init_data_json_platform_matching_bam(self):
        CreateLongReadInputFiles(directory=[self.pacbio_test_dir], outdir=self.out_dir, platform="PACBIO",
                                 **self._data_json_args({"HG004": {"platform": "PACBIO"}}, ["platform:PACBIO"])).init()
        units_df = pd.read_csv(os.path.join(self.out_dir, "units.tsv"), sep="\t")
        self.assertEqual(units_df["platform"].tolist(), ["PACBIO"])

    def test_init_ont_data_json_extra_units_column(self):
        samples = {"sample1": {"type": "T", "kit": "LSK114", "adapter": "CCCC"}, "barcode01": {}}

        CreateLongReadInputFiles(directory=[self.ont_test_dir], outdir=self.out_dir, platform="ONT",
                                 **self._data_json_args(samples, ["type:N", "kit:NA", "adapter:AAAA"])).init()

        units_df = pd.read_csv(os.path.join(self.out_dir, "units.tsv"), sep="\t", keep_default_na=False)
        self.assertEqual(list(units_df.columns), ["sample", "type", "platform", "machine", "processing_unit", "run_id",
                                                  "barcode", "methylation", "basecalling_model", "bam", "adapter", "kit"])
        units_df = units_df.set_index("sample")
        self.assertEqual(units_df.loc["sample1", ["type", "kit", "adapter"]].tolist(), ["T", "LSK114", "CCCC"])
        self.assertEqual(units_df.loc["barcode01", ["type", "kit", "adapter"]].tolist(), ["N", "NA", "AAAA"])

    def test_init_data_json_units_column_clashing_with_bam_column(self):
        creator = CreateLongReadInputFiles(directory=[self.pacbio_test_dir], outdir=self.out_dir, platform="PACBIO",
                                           **self._data_json_args({"HG004": {}}, ["barcode:NNNN"]))
        with self.assertRaises(SystemExit):
            creator.init()


if __name__ == "__main__":
    unittest.main()
