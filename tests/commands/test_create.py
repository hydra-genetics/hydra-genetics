import unittest
import os
import gzip
import json
import shutil
import tempfile
import pandas as pd
from hydra_genetics.commands.create import CreateInputFiles


class TestCreateInputFiles(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.out_dir = tempfile.mkdtemp()

        test_file_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.abspath(os.path.join(test_file_dir, "..", ".."))
        self.src_fastq_dir = os.path.join(repo_root, ".tests", "integration")

        self.fastq_dir = os.path.join(self.test_dir, "fastq")
        os.makedirs(self.fastq_dir)

        # Two normal-size, distinct real samples (same machine/flowcell/lane headers, different content)
        shutil.copy(
            os.path.join(self.src_fastq_dir, "HD827sonic_testing1_S1_R1.fastq.gz"),
            os.path.join(self.fastq_dir, "SAMPLEA_R1.fastq.gz"))
        shutil.copy(
            os.path.join(self.src_fastq_dir, "HD827sonic_testing1_S1_R2.fastq.gz"),
            os.path.join(self.fastq_dir, "SAMPLEA_R2.fastq.gz"))
        shutil.copy(
            os.path.join(self.src_fastq_dir, "HD827sonic_testing2_R1.fastq.gz"),
            os.path.join(self.fastq_dir, "SAMPLEB_R1.fastq.gz"))
        shutil.copy(
            os.path.join(self.src_fastq_dir, "HD827sonic_testing2_R2.fastq.gz"),
            os.path.join(self.fastq_dir, "SAMPLEB_R2.fastq.gz"))

        # A deliberately tiny sample: just the first read, truncated from the same real fixture, so
        # extract_run_information still has one real, parseable read header to work with.
        for read in ["R1", "R2"]:
            src = os.path.join(self.src_fastq_dir, "HD827sonic_testing3_{}.fastq.gz".format(read))
            dst = os.path.join(self.fastq_dir, "SAMPLETINY_{}.fastq.gz".format(read))
            with gzip.open(src, "rt") as fh_in:
                first_read = "".join(fh_in.readline() for _ in range(4))
            with gzip.open(dst, "wt") as fh_out:
                fh_out.write(first_read)

    def tearDown(self):
        shutil.rmtree(self.test_dir)
        shutil.rmtree(self.out_dir)

    def _run(self, **kwargs):
        original_cwd = os.getcwd()
        os.chdir(self.out_dir)
        try:
            # read_number_regex matches the CLI's actual default (-R([12]{1})_); the class's own
            # internal default captures "R1"/"R2" including the letter, which downstream code can't
            # use as-is (a pre-existing inconsistency, unrelated to --min-file-size, not fixed here).
            creator = CreateInputFiles(
                directory=[self.fastq_dir], outdir=self.out_dir, read_number_regex=r"_R([12]{1})[_.]", **kwargs)
            creator.init()
        finally:
            os.chdir(original_cwd)

    def test_init_data_json_and_data_columns_must_be_given_together(self):
        both = {"data_json": os.path.join(self.src_fastq_dir, "samples_and_settings.json"),
                "data_columns": os.path.join(self.src_fastq_dir, "columns_added_to_tsv_files.json")}
        for missing in ["data_json", "data_columns"]:
            with self.subTest(missing=missing):
                kwargs = {key: value for key, value in both.items() if key != missing}
                with self.assertLogs("hydra_genetics.commands.create", level="ERROR"):
                    with self.assertRaises(SystemExit) as cm:
                        self._run(**kwargs)
                self.assertNotEqual(cm.exception.code, 0)
                self.assertFalse(os.path.exists(os.path.join(self.out_dir, "samples.tsv")))

    def _data_json_args(self, samples):
        """Write --data-json/--data-columns files, return them as CreateInputFiles kwargs."""
        data_json = os.path.join(self.test_dir, "data.json")
        data_columns = os.path.join(self.test_dir, "columns.json")
        with open(data_json, "w") as fh:
            json.dump({"samples": {sample: {"settings": settings} for sample, settings in samples.items()}}, fh)
        with open(data_columns, "w") as fh:
            json.dump({"samples": ["samples.{SAMPLE}.settings.tumor_content:1.0"],
                       "units": ["samples.{SAMPLE}.settings.type:N", "samples.{SAMPLE}.settings.kit:NA"]}, fh)
        return {"data_json": data_json, "data_columns": data_columns}

    def _write_old_outputs(self, names=("samples.tsv", "units.tsv")):
        for name in names:
            with open(os.path.join(self.out_dir, name), "w") as fh:
                fh.write("old " + name)

    def _assert_old_outputs(self, names=("samples.tsv", "units.tsv")):
        for name in names:
            with open(os.path.join(self.out_dir, name)) as fh:
                self.assertEqual(fh.read(), "old " + name)

    def test_init_data_json_columns(self):
        samples = {"SAMPLEA": {"tumor_content": 0.4, "type": "T", "kit": "K1"},
                   "SAMPLEB": {"type": "R"},
                   "SAMPLETINY": {}}
        self._run(**self._data_json_args(samples))

        samples_df = pd.read_csv(os.path.join(self.out_dir, "samples.tsv"), sep="\t").set_index("sample")
        self.assertEqual(samples_df["tumor_content"].to_dict(), {"SAMPLEA": 0.4, "SAMPLEB": 1.0, "SAMPLETINY": 1.0})
        units_df = pd.read_csv(os.path.join(self.out_dir, "units.tsv"), sep="\t",
                               keep_default_na=False).set_index("sample")
        self.assertEqual(list(units_df.columns)[-2:], ["adapter", "kit"])
        self.assertEqual(units_df["type"].to_dict(), {"SAMPLEA": "T", "SAMPLEB": "R", "SAMPLETINY": "N"})
        self.assertEqual(units_df["kit"].to_dict(), {"SAMPLEA": "K1", "SAMPLEB": "NA", "SAMPLETINY": "NA"})

    def test_init_sample_missing_from_data_json(self):
        # SAMPLETINY would be dropped by --min-file-size, but every sample found must be in the JSON
        self._write_old_outputs()
        with self.assertLogs("hydra_genetics.commands.create", level="ERROR") as logs:
            with self.assertRaises(SystemExit) as cm:
                self._run(force=True, min_file_size=10000, **self._data_json_args({"SAMPLEA": {}, "SAMPLEB": {}}))
        self.assertNotEqual(cm.exception.code, 0)
        self.assertTrue(any("SAMPLETINY" in line for line in logs.output), logs.output)
        self._assert_old_outputs()
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "excluded_samples_mqc.tsv")))

    def test_init_empty_data_json(self):
        kwargs = self._data_json_args({})
        with open(kwargs["data_json"], "w") as fh:
            json.dump({}, fh)
        self._write_old_outputs()
        with self.assertLogs("hydra_genetics.commands.create", level="ERROR") as logs:
            with self.assertRaises(SystemExit):
                self._run(force=True, **kwargs)
        self.assertTrue(any("SAMPLEA, SAMPLEB, SAMPLETINY" in line for line in logs.output), logs.output)
        self._assert_old_outputs()

    def test_init_existing_units_without_force_leaves_samples_untouched(self):
        self._write_old_outputs(["units.tsv"])
        with self.assertRaises(SystemExit):
            self._run(min_file_size=10000)
        self._assert_old_outputs(["units.tsv"])
        for name in ["samples.tsv", "excluded_samples_mqc.tsv"]:
            self.assertFalse(os.path.exists(os.path.join(self.out_dir, name)), name)

    def test_init_incorrect_number_of_fastq_files_leaves_outputs_untouched(self):
        # R1 and R2 of SAMPLEODD claim different lanes, so each lane gets a single fastq file
        src = os.path.join(self.src_fastq_dir, "HD827sonic_testing1_S1_R1.fastq.gz")
        with gzip.open(src, "rt") as fh_in:
            first_read = "".join(fh_in.readline() for _ in range(4))
        for read, lane in [("R1", "1"), ("R2", "2")]:
            header_fields = first_read.split(":")
            header_fields[3] = lane
            with gzip.open(os.path.join(self.fastq_dir, "SAMPLEODD_{}.fastq.gz".format(read)), "wt") as fh_out:
                fh_out.write(":".join(header_fields))
        self._write_old_outputs()
        with self.assertRaisesRegex(ValueError, "Incorrect number of fastq-files"):
            self._run(force=True)
        self._assert_old_outputs()

    def test_init_without_min_file_size_keeps_all_samples(self):
        self._run()
        samples_df = pd.read_csv(os.path.join(self.out_dir, "samples.tsv"), sep="\t")
        self.assertEqual(sorted(samples_df["sample"].values), ["SAMPLEA", "SAMPLEB", "SAMPLETINY"])
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "excluded_samples_mqc.tsv")))

    def test_init_with_min_file_size_excludes_tiny_sample(self):
        self._run(min_file_size=10000)

        samples_df = pd.read_csv(os.path.join(self.out_dir, "samples.tsv"), sep="\t")
        self.assertEqual(sorted(samples_df["sample"].values), ["SAMPLEA", "SAMPLEB"])

        units_df = pd.read_csv(os.path.join(self.out_dir, "units.tsv"), sep="\t")
        self.assertEqual(sorted(units_df["sample"].unique()), ["SAMPLEA", "SAMPLEB"])
        # Both mates of each surviving sample should be present
        self.assertEqual(len(units_df), 2)

        excluded_path = os.path.join(self.out_dir, "excluded_samples_mqc.tsv")
        self.assertTrue(os.path.exists(excluded_path))
        with open(excluded_path) as fh:
            content = fh.read()
        self.assertIn("SAMPLETINY", content)
        self.assertNotIn("SAMPLEA\t", content)
        self.assertNotIn("SAMPLEB\t", content)

    def test_init_min_file_size_header_only_when_nothing_excluded(self):
        self._run(min_file_size=100)  # below even the tiny sample's size

        samples_df = pd.read_csv(os.path.join(self.out_dir, "samples.tsv"), sep="\t")
        self.assertEqual(sorted(samples_df["sample"].values), ["SAMPLEA", "SAMPLEB", "SAMPLETINY"])

        excluded_path = os.path.join(self.out_dir, "excluded_samples_mqc.tsv")
        self.assertTrue(os.path.exists(excluded_path))
        with open(excluded_path) as fh:
            lines = [line for line in fh if not line.startswith("#")]
        # Header row only, no excluded-sample data rows
        self.assertEqual(len(lines), 1)

    def test_init_writes_files_to_outdir_not_cwd(self):
        original_cwd = os.getcwd()
        cwd_dir = tempfile.mkdtemp()
        os.chdir(cwd_dir)
        try:
            creator = CreateInputFiles(
                directory=[self.fastq_dir], outdir=self.out_dir, read_number_regex=r"_R([12]{1})[_.]",
                min_file_size=10000)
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
        creator = CreateInputFiles(
            directory=[self.fastq_dir], outdir=new_outdir, read_number_regex=r"_R([12]{1})[_.]",
            min_file_size=10000)
        creator.init()
        for file_name in ["samples.tsv", "units.tsv", "excluded_samples_mqc.tsv"]:
            self.assertTrue(os.path.exists(os.path.join(new_outdir, file_name)), file_name)

    def test_init_existing_file_in_outdir_requires_force(self):
        kwargs = dict(directory=[self.fastq_dir], outdir=self.out_dir, read_number_regex=r"_R([12]{1})[_.]")
        CreateInputFiles(**kwargs).init()
        units_path = os.path.join(self.out_dir, "units.tsv")
        with open(units_path, "w") as fh:
            fh.write("sentinel")

        with self.assertRaises(SystemExit):
            CreateInputFiles(**kwargs).init()
        with open(units_path) as fh:
            self.assertEqual(fh.read(), "sentinel")

        CreateInputFiles(force=True, **kwargs).init()
        with open(units_path) as fh:
            self.assertNotEqual(fh.read(), "sentinel")

    def test_init_relative_directory_gives_absolute_paths_in_units(self):
        original_cwd = os.getcwd()
        os.chdir(self.test_dir)
        try:
            creator = CreateInputFiles(
                directory=["fastq"], outdir=self.out_dir, read_number_regex=r"_R([12]{1})[_.]")
            creator.init()
        finally:
            os.chdir(original_cwd)
        units_df = pd.read_csv(os.path.join(self.out_dir, "units.tsv"), sep="\t")
        for column in ["fastq1", "fastq2"]:
            for path in units_df[column]:
                self.assertTrue(os.path.isabs(path), path)
                self.assertTrue(os.path.isfile(path), path)

    def test_init_min_file_size_excludes_all_hard_fails_and_writes_mqc(self):
        original_cwd = os.getcwd()
        os.chdir(self.out_dir)
        try:
            creator = CreateInputFiles(
                directory=[self.fastq_dir], outdir=self.out_dir, read_number_regex=r"_R([12]{1})[_.]",
                min_file_size=999999999)
            with self.assertRaises(SystemExit):
                creator.init()
        finally:
            os.chdir(original_cwd)

        # The mqc file must exist even though every sample was excluded -- that's the whole point of it.
        excluded_path = os.path.join(self.out_dir, "excluded_samples_mqc.tsv")
        self.assertTrue(os.path.exists(excluded_path))
        with open(excluded_path) as fh:
            content = fh.read()
        for sample in ["SAMPLEA", "SAMPLEB", "SAMPLETINY"]:
            self.assertIn(sample, content)
        # samples.tsv/units.tsv must NOT have been written -- fail fast before any output
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "samples.tsv")))
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "units.tsv")))


if __name__ == "__main__":
    unittest.main()
