# vim: syntax=python tabstop=4 expandtab
# coding: utf-8

from collections import OrderedDict
import gzip
import re

from hydra_genetics.utils.models.hotspot import Hotspot
from hydra_genetics.utils.models.hotspot import ReportClass


class Reader(object):

    def __init__(self, filename, compressed=None, strict_whitespace=False, encoding='utf-8'):
        super().__init__()

        if not filename:
            raise ValueError("A filepath needs to be specified: %r" % filename)

        if compressed is None:
            compressed = filename.endswith('.gz')

        self._reader = gzip.open(filename, 'rt', encoding=encoding) if compressed else open(filename, 'rt', encoding=encoding)
        self.filename = filename

        self._separator = '\t'

        self._row_pattern = re.compile(self._separator)

        self.reader = (line.rstrip() for line in self._reader)

        self._parse_header()

        self.mapper = dict()

    def __del__(self):
        reader = getattr(self, '_reader', None)
        if reader and not reader.closed:
            reader.close()

    def _parse_header(self):
        line = next(self.reader)
        if not line.startswith("#"):
            raise Exception("Missing header row!")
        line = line.lstrip("#")
        self.header = OrderedDict([(name.upper(), index) for index, name in enumerate(line.split("\t"))])

    def __iter__(self):
        return self

    def next(self):
        return self.__next__()

    def __next__(self):
        '''Return the next record in the file.'''
        line = next(self.reader)
        row = self._row_pattern.split(line.rstrip())
        chrom = row[self.header['CHR']]

        start = int(row[self.header['START']])
        stop = int(row[self.header['END']])
        gene = row[self.header['GENE']]

        cds = row[self.header['CDS_MUTATION_SYNTAX']]
        aa = row[self.header['AA_MUTATION_SYNTAX']]
        report = ReportClass[row[self.header['REPORT']]]
        comment = row[self.header['COMMENT']]
        exon = row[self.header['EXON']]
        accession_numbber = row[self.header['ACCESSION_NUMBER']]
        print_all = False
        if report == ReportClass.region_all:
            print_all = True
        always_print = False
        if report == ReportClass.hotspot or report == ReportClass.region_all:
            always_print = True

        return Hotspot(chrom, start, stop, gene, cds, aa, report, comment, exon, accession_numbber, always_print, print_all)
