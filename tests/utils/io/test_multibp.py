# vim: syntax=python tabstop=4 expandtab
# coding: utf-8

import gzip
import os
import shutil
import tempfile
import unittest

ROWS = [
    "chr7\t140453135\t140453136\tCA\tTT\tBRAF\tc.1798_1799delGTinsAA\tp.V600K\tNM_004333.4\n",
    "chr12\t25398280\t25398281\tCC\tAA\tKRAS\tc.34_35delGGinsTT\tp.G12F\tNM_004985.3\n",
]


class TestMultiBpReader(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.mkdtemp()
        self.plain = os.path.join(self.tempdir, "multibp.tsv")
        with open(self.plain, 'w') as multibp:
            multibp.writelines(ROWS)

    def tearDown(self):
        shutil.rmtree(self.tempdir)

    def _gzip_fixture(self, name):
        path = os.path.join(self.tempdir, name)
        with open(self.plain, 'rb') as source, gzip.open(path, 'wb') as target:
            shutil.copyfileobj(source, target)
        return path

    def _records(self, reader):
        return [(r.CHROMOSOME, r.START, r.STOP, r.REFERENCE, r.VARIANT, r.GENE, r.CDS_CHANGE, r.AA_CHANGE, r.TRANSCRIPT)
                for r in reader]

    def test_plain_file(self):
        from hydra_genetics.utils.io.multibp import Reader
        self.assertEqual([
            ("chr7", "140453135", "140453136", "CA", "TT", "BRAF", "c.1798_1799delGTinsAA", "p.V600K", "NM_004333"),
            ("chr12", "25398280", "25398281", "CC", "AA", "KRAS", "c.34_35delGGinsTT", "p.G12F", "NM_004985"),
        ], self._records(Reader(self.plain)))

    def test_gzipped_file(self):
        from hydra_genetics.utils.io.multibp import Reader
        expected = self._records(Reader(self.plain))
        self.assertEqual(expected, self._records(Reader(self._gzip_fixture("multibp.tsv.gz"))))

    def test_gzipped_file_compressed_flag(self):
        from hydra_genetics.utils.io.multibp import Reader
        expected = self._records(Reader(self.plain))
        self.assertEqual(expected, self._records(Reader(self._gzip_fixture("multibp_no_suffix"), compressed=True)))

    def test_missing_filename(self):
        from hydra_genetics.utils.io.multibp import Reader
        with self.assertRaisesRegex(ValueError, "A filepath needs to be specified"):
            Reader("")


if __name__ == '__main__':
    unittest.main()
