import pysam
import re
import warnings
import logging

from hydra_genetics.utils.models.hotspot import ReportClass


def format_report_type(hotspot):
    if hotspot.REPORT == ReportClass.region or hotspot.REPORT == ReportClass.region_all:
        return "3-check"
    elif hotspot.REPORT == ReportClass.hotspot:
        return "1-hotspot"
    else:
        raise Exception("Unhandled case")


def get_annotation_data(data_extracter, mapper):
    return lambda variant, field: data_extracter(variant, mapper[field])


def get_annotation_data_vep(field_dict, transcript_dict=None):
    def extractor(variant, info_name):
        data = None
        if not transcript_dict:
            try:
                data = variant.info['CSQ'][0].split("|")[field_dict[info_name]]
            except KeyError:
                return None
        else:
            variant_key = f"{variant.chrom}_{variant.start}_{variant.stop}_{variant.ref}_{','.join(variant.alts)}"
            transcript = transcript_dict.get(variant_key)
            try:
                if transcript is not None:
                    for transcript_data in variant.info['CSQ']:
                        if transcript_data.split("|")[field_dict['Feature']].startswith(transcript):
                            data = transcript_data.split("|")[field_dict[info_name]]
                if data is None:
                    data = variant.info['CSQ'][0].split("|")[field_dict[info_name]]
            except KeyError:
                return None
        if data == "":
            return None
        return data
    return extractor


def regex_extract(value, regex):
    search_result = re.search(regex, value)
    if search_result is None:
        return "-"
    else:
        return search_result[1]


def get_info_field(variant, info_name):
    if isinstance(variant, pysam.VariantRecord):
        try:
            data = variant.info[info_name]
            if isinstance(data, tuple):
                return ",".join(map(str, data))
            return data
        except KeyError:
            return None
    return None


def get_annotation_data_format(sample_index):
    return lambda variant, field: variant.samples[sample_index].get(field, None)


def get_annotation_data_info(variant, info_name):
    return variant.info.get(info_name, None)


def get_report_type(variant, hotspot):
    if isinstance(variant, pysam.VariantRecord):
        if hotspot.REPORT == ReportClass.region or hotspot.REPORT == ReportClass.region_all:
            return "3-check"
        if is_indel(variant) or is_multibp_sub(variant):
            return "2-indel"
    return "1-hotspot"


def get_sample_value(variant, sample):
    if isinstance(variant, pysam.VariantRecord):
        return variant.samples[sample]


def get_read_level(read_levels, rd):
    try:
        for (level, depth_status, analyzable) in read_levels:
            rd = int(rd)
            if rd >= int(level):
                return (depth_status, analyzable)
    except ValueError:
        pass
    return ("-", "zero")


def is_indel(variant):
    if len(variant.alleles) != 2:
        raise Exception("Unhandled case: " + str(variant.alleles))
    return (len(variant.alleles[0]) == 1 and len(variant.alleles[1]) > 1) or \
           (len(variant.alleles[1]) == 1 and len(variant.alleles[0]) > 1)


def is_multibp_sub(variant):
    if len(variant.alleles) != 2:
        raise Exception("Unhandled case: " + str(variant.alleles))
    return len(variant.alleles[0]) > 1 and len(variant.alleles[1]) > 1


def clinical_flagged(variant):
    if isinstance(variant, pysam.VariantRecord):
        rs = get_annotation_data_info(variant, 'snp138').startswith("rs")
        nonflagged = get_annotation_data_info(variant, 'snp138NonFlagged')
        if rs and ("-" == nonflagged or nonflagged == "."):
            return "Yes"
        else:
            return "No"
