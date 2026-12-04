# vim: syntax=python tabstop=4 expandtab
# coding: utf-8

import gzip
import os
import shutil
import tempfile
import unittest

import pytest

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


NON_ASCII_MULTIBP = "chr7\t140453135\t140453136\tCA\tTT\tBRAF\tc.1798_1799delGTinsAA\tp.V600K µ\tNM_004333.4\n"


def _write_plain_and_gzip(tmp_path, content):
    plain = tmp_path / "multibp.tsv"
    plain.write_text(content, encoding="utf-8")
    gzipped = tmp_path / "multibp.tsv.gz"
    with gzip.open(str(gzipped), "wt", encoding="utf-8") as handle:
        handle.write(content)
    return str(plain), str(gzipped)


def test_non_ascii_plain_and_gzip_give_same_records(tmp_path):
    from hydra_genetics.utils.io.multibp import Reader
    plain, gzipped = _write_plain_and_gzip(tmp_path, NON_ASCII_MULTIBP)

    def records(path, **kwargs):
        return [(r.CHROMOSOME, r.START, r.STOP, r.REFERENCE, r.VARIANT, r.GENE, r.CDS_CHANGE, r.AA_CHANGE, r.TRANSCRIPT)
                for r in Reader(path, **kwargs)]

    assert records(plain) == records(gzipped)
    assert records(plain, encoding="utf-8") == records(gzipped, encoding="utf-8")
    assert records(gzipped, encoding="utf-8")[0][7] == "p.V600K µ"


def test_plain_file_default_encoding_matches_open(tmp_path):
    # Without an explicit encoding, plain files decode as open() does (the locale's encoding), as before #471.
    from hydra_genetics.utils.io.multibp import Reader
    plain, _ = _write_plain_and_gzip(tmp_path, NON_ASCII_MULTIBP)
    with open(plain) as handle:
        expected = handle.read().split("\t")[7]
    assert next(Reader(plain)).AA_CHANGE == expected


def test_explicit_ascii_encoding_is_respected(tmp_path):
    from hydra_genetics.utils.io.multibp import Reader
    for path in _write_plain_and_gzip(tmp_path, NON_ASCII_MULTIBP):
        with pytest.raises(UnicodeDecodeError):
            list(Reader(path, encoding="ascii"))


if __name__ == '__main__':
    unittest.main()
