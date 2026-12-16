#!/usr/bin/env python
"""Creates a hydra-core pipeline matching the current
organization's specification based on a template.
"""

from datetime import date
import git
import glob
import gzip
import logging
import jinja2
import importlib.util
import json
import keyword
import pathlib
import os
import re
import pandas as pd
import pysam
import shutil
import sys
import hydra_genetics

log = logging.getLogger(__name__)

DEFAULT_MIN_SNAKEMAKE_VERSION = "7.8.0"


def next_major_version(version):
    """
    Return the next major version of a version string, ex 7.8.0 -> 8

    :param version: version string made of one to three dot separated numbers, ex 7, 7.8 or 7.8.0
    :type version: string

    :raises ValueError: if version is not one to three dot separated numbers, ex 7.invalid

    :return: next major version
    :rtype: string
    """
    if not re.fullmatch(r"\d+(\.\d+){0,2}", version):
        raise ValueError(f"Invalid version '{version}', expected MAJOR[.MINOR[.PATCH]], ex 7.8.0")
    return str(int(version.split(".")[0]) + 1)


def check_min_snakemake_version(version):
    """
    Return the next major version of a min snakemake version for a new pipeline, ex 7.8.0 -> 8

    The pipeline's requirements.txt pins snakemake to [version, next major version), so the major version has to be
    the one hydra-genetics itself depends on, i.e. the one of DEFAULT_MIN_SNAKEMAKE_VERSION. Otherwise the
    requirements could not be installed together with hydra-genetics.

    :param version: version string made of one to three dot separated numbers, ex 7, 7.8 or 7.8.0
    :type version: string

    :raises ValueError: if version is not one to three dot separated numbers, or has an unsupported major version

    :return: next major version
    :rtype: string
    """
    next_major = next_major_version(version)
    supported_next_major = next_major_version(DEFAULT_MIN_SNAKEMAKE_VERSION)
    if next_major != supported_next_major:
        raise ValueError(f"Unsupported snakemake version '{version}', this version of hydra-genetics only supports "
                         f"snakemake {int(supported_next_major) - 1}, ex {DEFAULT_MIN_SNAKEMAKE_VERSION}")
    return next_major


class PipelineCreate(object):
    """Creates a hydra-genetics pipeline.
    Args:
        name (str): Name for the pipeline.
        description (str): Description for the pipeline.
        author (str): Authors name
        email (str): Authors email
        version (str): Version flag. Semantic versioning only. Defaults to `1.0dev`.
        min_snakemake_version (str): min snakemake version, the generated pipeline requires
            snakemake >= min_snakemake_version and < the next major version
        git_user: (str) username on github
        no_git (bool): Prevents the creation of a local Git repository for the pipeline. Defaults to False.
        force (bool): Overwrites a given workflow directory with the same name. Defaults to False.
            May the force be with you.
        outdir (str): Path to the local output directory.
    """
    def __init__(self, name, description, author, email, version="0.0.1", min_snakemake_version=DEFAULT_MIN_SNAKEMAKE_VERSION,
                 git_user=None, no_git=False, force=False, outdir=None):
        self.short_name = name.lower().replace(r"/\s+/", "-").replace("hydra-genetics/", "").replace("/", "-")
        self.name = f"{self.short_name}"
        self.description = description
        self.author = author
        self.email = email
        self.version = version
        self.min_snakemake_version = min_snakemake_version
        self.max_snakemake_version = check_min_snakemake_version(min_snakemake_version)
        self.git_user = git_user
        self.no_git = no_git
        self.force = force
        self.year = date.today().year
        self.outdir = outdir
        if not self.outdir:
            self.outdir = os.path.join(os.getcwd(), self.name)

    def init_pipeline(self):
        """Creates the hydra_genetics pipeline."""
        log.info(f"Creating pipeline: {self.short_name}")
        if os.path.exists(self.outdir):
            if self.force:
                log.warning(f"Output directory '{self.outdir}' exists - continuing as --force specified")
            else:
                log.error(f"Output directory '{self.outdir}' exists!")
                log.info("Use -f / --force to overwrite existing files")
                sys.exit(1)
        else:
            os.makedirs(self.outdir)

        env = jinja2.Environment(
           loader=jinja2.PackageLoader("hydra_genetics", "pipeline-template"), keep_trailing_newline=True
        )

        template_dir = os.path.join(os.path.dirname(__file__), "../pipeline-template")
        object_attrs = vars(self)
        template_files = list(pathlib.Path(template_dir).glob("**/*"))
        ignore_strs = [".pyc", "__pycache__", ".pyo", ".pyd", ".DS_Store", ".egg", ".snakemake"]
        log.info("Adding folder and files")
        for template_fn_path_obj in template_files:
            template_fn_path = str(template_fn_path_obj)
            if any([s in template_fn_path for s in ignore_strs]):
                log.debug(f"Ignoring '{template_fn_path}' in jinja2 template creation")
                continue

            template_fn = os.path.relpath(template_fn_path, template_dir)
            output_path = os.path.join(self.outdir, template_fn)

            if os.path.isdir(template_fn_path_obj):
                log.debug(f"Creating directory: '{output_path}'")
                if os.path.exists(output_path):
                    if self.force:
                        log.warning(f"Output directory '{output_path}' exists - continuing as --force specified")
                    else:
                        log.error(f"Output directory '{output_path}' exists!")
                        log.info("Use -f / --force to overwrite existing files")
                        sys.exit(1)
                else:
                    os.makedirs(output_path)
                continue

            log.debug(f"Rendering template file: '{template_fn}'")

            if template_fn.endswith(".png"):
                shutil.copy(os.path.join(template_dir, template_fn), output_path)
            else:
                j_template = env.get_template(template_fn)
                rendered_output = j_template.render(object_attrs)

                # Write to the pipeline output file
                with open(output_path, "w") as fh:
                    log.debug(f"Writing to output file: '{output_path}'")
                    fh.write(rendered_output)

        if not self.no_git:
            self.git_init_pipeline()

    def git_init_pipeline(self):
        """Initialises the new pipeline as a Git repository and submits first commit."""
        log.info("Initialising pipeline git repository")
        repo = git.Repo.init(self.outdir, initial_branch='main')
        repo.git.add(A=True)
        repo.index.commit(f"initial template build from hydra-genetics/tools, version {hydra_genetics.__version__}")
        # Add TEMPLATE branch to git repository
        repo.git.branch("develop")
        log.info(
            "Done. Remember to add a remote and push to GitHub:\n"
            f"[white on grey23] cd {self.outdir} \n"
            " git remote add origin git@github.com:USERNAME/REPO_NAME.git \n"
            " git push --all origin                                       "
        )


# Names used inside hydra_genetics/script-template, a script named after one of them would break the stubs
SCRIPT_STUB_NAMES = {"input_file", "output_file", "tmp_path"}


class RuleCreate(object):
    """Creates a hydra-genetics rule.
    Args:
        command (str): Name of the rule, command that will be run.
        tool (str): tool that will be used to run the command, ex samtools (optional)
        module (str): Name of module where rule will be added.
        author (str): Authors name
        email (str): Authors email
        outdir (str): Path to the local output directory.
        script (bool): create a rule that runs workflow/scripts/<command>.py, plus a stub script and test

        if a tool and command are both provided the rule will be named tool_command, unless script is set:
        then the rule is named command and tool only selects the .smk file
    """
    def __init__(self, command, module, author, email, tool=None, outdir=None, script=False):
        self.command = command
        self.tool = tool
        self.script = script
        self.module_name = module
        self.author = author
        self.email = email
        self.year = date.today().year

        if not outdir:
            self.outdir = os.getcwd()
        else:
            self.outdir = os.path.abspath(outdir)

    def init_rule(self):
        """Creates the hydra_genetics rule."""
        outdir = os.path.normpath(os.path.join(self.outdir, self.module_name))
        if not os.path.exists(outdir):
            outdir_temp = outdir
            outdir = os.path.join(os.path.dirname(self.outdir), self.module_name)
            if not os.path.exists(outdir):
                log.error(f"Can not find module directory, tried with:\n'{outdir_temp}'\n'{outdir}'")
                exit(1)
        outdir_workflow = os.path.join(outdir, "workflow")
        # Rule path
        output_rules = os.path.join(outdir_workflow, "rules")

        # Schema path
        output_schemas = os.path.join(outdir_workflow, "schemas")
        output_schemas_config = os.path.join(output_schemas, "config.schema.yaml")
        output_schemas_resources = os.path.join(output_schemas, "resources.schema.yaml")
        output_schemas_rule = os.path.join(output_schemas, "rules.schema.yaml")

        # Docs software path
        output_docs_software = os.path.join(outdir, "docs", "softwares.md")

        if not os.path.exists(output_rules):
            log.error(f"Can not find output directory '{output_rules}'")
            sys.exit(2)
        self.append_rule = False
        self.name = self.command
        if self.tool is None:
            self.filename_rulename = f"{self.name}__{self.name}"
            log.info(f"Creating rule: '{output_rules}/{self.name}.smk'")
            output_rule = os.path.join(output_rules, f"{self.name}.smk")
        else:
            if not self.script:
                self.name = f"{self.tool}_{self.name}"
            self.filename_rulename = f"{self.tool}__{self.name}"
            if os.path.exists(os.path.join(output_rules, f"{self.tool}.smk")):
                log.info(f"Adding entry {self.name} to smk '{outdir}/{self.tool}.smk'")
                output_rule = os.path.join(output_rules, f"{self.tool}.smk")
                self.append_rule = True
            else:
                log.info(f"Creating smk file: '{output_rules}/{self.tool}.smk' with rule {self.name}")
                output_rule = os.path.join(output_rules, f"{self.tool}.smk")
        if os.path.exists(output_rule) and self.tool is None:
            log.error(f"Rule already exists '{output_rule}'")
            sys.exit(4)

        # Snakemake rule names must be unique across the whole workflow, not only within the .smk file
        rule_definition = re.compile(rf"^\s*(rule|checkpoint)\s+{re.escape(self.name)}\s*:")
        rule_files = sorted(pathlib.Path(output_rules).glob("**/*.smk")) + [pathlib.Path(outdir_workflow, "Snakefile")]
        for rule_file in rule_files:
            if not rule_file.is_file():
                continue
            with open(rule_file) as lines:
                if any(rule_definition.match(line) for line in lines):
                    log.error(f"rule {self.name} already found in file {rule_file}")
                    sys.exit(6)

        output_scripts = os.path.join(outdir_workflow, "scripts")
        output_script_files = {
            "script.py.jinja": os.path.join(output_scripts, f"{self.command}.py"),
            "test_script.py.jinja": os.path.join(output_scripts, f"test_{self.command}.py"),
        }
        if self.script:
            if not self.command.isidentifier() or keyword.iskeyword(self.command):
                log.error(f"'{self.command}' is not a valid Python module/function name, required with --script")
                sys.exit(8)
            if self.command.startswith("test_") or self.command in SCRIPT_STUB_NAMES:
                log.error(f"'{self.command}' can not be used with --script: it clashes with the generated script/test stubs")
                sys.exit(8)
            if importlib.util.find_spec(self.command) is not None:
                log.error(f"'{self.command}' can not be used with --script: it shadows the existing Python module "
                          f"'{self.command}', which the generated test would import instead")
                sys.exit(8)
            for script_file in output_script_files.values():
                if os.path.exists(script_file):
                    log.error(f"Script already exists '{script_file}'")
                    sys.exit(7)

        if not os.path.exists(output_schemas):
            log.info(f"Creating schema folder {output_schemas}")
            os.mkdir(output_schemas)

        if not os.path.exists(output_schemas_config):
            log.info(f"Creating config schema file {output_schemas_config}")
            self.append_schema_config = False
        else:
            log.info(f"Appending to config schema file {output_schemas_config}")
            self.append_schema_config = True

        if not os.path.exists(output_schemas_resources):
            log.info(f"Creating resources schema file {output_schemas_resources}")
            self.append_schema_resources = False
        else:
            log.info(f"Appending to resources schema file {output_schemas_resources}")
            self.append_schema_resources = True

        if not os.path.exists(output_schemas_rule):
            log.info(f"Creating rule schema file {output_schemas_rule}")
            self.append_schema_rule = False
        else:
            log.info(f"Appending to rule schema file {output_schemas_rule}")
            self.append_schema_rule = True

        if not os.path.exists(output_docs_software):
            log.info(f"Creating docs file {output_docs_software}")
            self.append_docs_software = False
            parent_dir = os.path.dirname(output_docs_software)
            if not os.path.exists(parent_dir):
                os.mkdir(parent_dir)
        else:
            log.info(f"Appending to docs file {output_docs_software}")
            self.append_docs_software = True

        env = jinja2.Environment(
            loader=jinja2.PackageLoader("hydra_genetics", "rule-template"), keep_trailing_newline=True
        )
        template_dir = os.path.join(os.path.dirname(__file__), "../rule-template")
        rename_files = {
            "skeleton_rule.smk": output_rule,
        }
        object_attrs = vars(self)
        template_files = list(pathlib.Path(template_dir).glob("**/*"))
        ignore_strs = [".pyc", "__pycache__", ".pyo", ".pyd", ".DS_Store", ".egg", ".snakemake"]
        log.info("Adding folder and files")
        for template_fn_path_obj in template_files:
            template_fn_path = str(template_fn_path_obj)
            if any([s in template_fn_path for s in ignore_strs]):
                log.debug(f"Ignoring '{template_fn_path}' in jinja2 template creation")
                continue

            template_fn = os.path.relpath(template_fn_path, template_dir)
            if template_fn.endswith(".smk"):
                output_path = output_rules
                self.append = self.append_rule
            elif template_fn.endswith("config.schema.yaml"):
                output_path = output_schemas_config
                self.append = self.append_schema_config
            elif template_fn.endswith("rules.schema.yaml"):
                output_path = output_schemas_rule
                self.append = self.append_schema_rule
            elif template_fn.endswith("resources.schema.yaml"):
                output_path = output_schemas_resources
                self.append = self.append_schema_resources
            elif template_fn.endswith(".md"):
                output_path = output_docs_software
                self.append = self.append_docs_software

            if template_fn in rename_files:
                output_path = os.path.join(outdir, rename_files[template_fn])

            log.info(f"Rendering template file: '{template_fn}' at {output_path}")
            j_template = env.get_template(template_fn)
            rendered_output = j_template.render(object_attrs, trim_blocks=False)

            if os.path.exists(output_path):
                with open(output_path, "r+") as fh:
                    lines = fh.readlines()
                    line_number = 0
                    for line in lines:
                        if line.startswith('required:'):
                            break
                        else:
                            line_number += 1
                    fh.seek(0)
                    lines.insert(line_number, rendered_output)
                    log.info(f"Appending to output file: '{output_path}'")
                    fh.writelines(lines)
            else:
                # Write to the content to a new file
                with open(output_path, "w") as fh:
                    log.info(f"Writing to new output file: '{output_path}'")
                    fh.write(rendered_output)
        if self.script:
            if not os.path.exists(output_scripts):
                log.info(f"Creating scripts folder {output_scripts}")
                os.makedirs(output_scripts)
            script_env = jinja2.Environment(
                loader=jinja2.PackageLoader("hydra_genetics", "script-template"), keep_trailing_newline=True
            )
            for template_fn, output_path in output_script_files.items():
                log.info(f"Writing script file: '{output_path}'")
                with open(output_path, "w") as fh:
                    fh.write(script_env.get_template(template_fn).render(object_attrs))
        snakefile = os.path.join(outdir_workflow, "Snakefile")
        with open(snakefile, 'r+') as fh:
            lines = fh.readlines()
            line_number = 0
            for line in lines:
                line_number += 1
                if line.startswith('include: "rules/common.smk"'):
                    break
            else:
                log.error(f"Could not find 'include: ../rules/common.smk' entry in Snakefile '{snakefile}'")
                sys.exit(1)
            fh.seek(0)
            if self.tool is not None and not self.append_rule:
                lines.insert(line_number, str(f"include: \"rules/{self.tool}.smk\"\n"))
            elif self.tool is None:
                lines.insert(line_number, str(f"include: \"rules/{self.command}.smk\"\n"))

            fh.writelines(lines)


class CreateInputFiles(object):
    """Creates a hydra-genetics input files samples.tsv and units.tsv.
    Args:
        directories (str): Path to dir that should be search.
        outdir (str): Path to the local output directory.
    """
    def __init__(self,
                 directory,
                 outdir=None,
                 post_file_modifier=None,
                 platform="Illumina",
                 sample_type="T",
                 sample_regex=r"^([A-Za-z0-9-]+)_.*\.fastq.gz",
                 read_number_regex="_(R[12]{1})[_.]{1}",
                 adapters="AGATCGGAAGAGCACACGTCTGAACTCCAGTCA,AGATCGGAAGAGCGTCGTGTAGGGAAAGAGTGT",
                 data_json=None,
                 data_columns=None,
                 tc=1.0,
                 force=False,
                 default_barcode=None,
                 validate_run_information=False,
                 ask_for_input=False,
                 occurrences_warning_th=0.9,
                 number_of_reads=200,
                 every_n_reads=1000,
                 min_file_size=None):
        """Configure input-file generation from short-read FASTQ directories.

        min_file_size is the minimum total FASTQ size in bytes per sample.
        None disables size filtering and the excluded-samples MultiQC report.
        Call init() to discover FASTQ files and write the output tables.
        """
        self.directory = directory
        self.outdir = outdir
        self.post_file_modifier = post_file_modifier
        self.platform = platform
        self.sample_type = sample_type
        self.sample_regex = sample_regex
        self.read_number_regex = read_number_regex
        self.adapters = adapters
        self.data_json = data_json
        self.data_columns = data_columns
        self.tc = tc
        self.force = force
        self.default_barcode = default_barcode
        self.validate_run_information = validate_run_information
        self.ask_for_input = ask_for_input
        self.occurrences_warning_th = occurrences_warning_th
        self.number_of_reads = number_of_reads
        self.every_n_reads = every_n_reads
        self.min_file_size = min_file_size

        if not self.outdir:
            self.outdir = os.getcwd()

    def init(self):
        """Creates the hydra_genetics pipeline input files."""
        log.info(f"Searching for fastq-files:")
        file_dict = {}
        data_json = {}
        data_columns = {}
        if self.data_json and self.data_columns:
            data_json = json.load(open(self.data_json))
            data_columns = json.load(open(self.data_columns))
            if 'units' in data_columns:
                data_columns['units'] = dict(map(lambda v: (v.split(":")[0].split(".")[-1],
                                                            (v.split(":")[1], v.split(":")[0].split("."))),
                                                 data_columns['units']))
            if 'samples' in data_columns:
                data_columns['samples'] = dict(map(lambda v: (v.split(":")[0].split(".")[-1],
                                                              (v.split(":")[1], v.split(":")[0].split('.'))),
                                                   data_columns['samples']))
        elif self.data_json or self.data_columns:
            log.error("Both --data-json and --data-columns need to be specified at the same time, not only one of them.")
            exit(1)
        for d in self.directory:
            # units.tsv is written to --outdir, so input paths must not depend on the current directory
            d = os.path.abspath(d)
            dir_files_found = 0
            log.info(f"Dir: %s" % d)
            for f in glob.glob('%s/**/*.fastq.gz' % d, recursive=True):
                if "Undetermined" in f:
                    continue
                temp_filename = os.path.basename(f)
                try:
                    samplename = re.search(self.sample_regex, temp_filename).group(1)
                    read = re.search(self.read_number_regex, temp_filename).group(1)
                    first_part = re.split(self.read_number_regex, temp_filename)[0]
                    log.debug("sample name: {}, read part: {}".format(samplename, read))
                    if samplename not in file_dict:
                        file_dict[samplename] = {}
                    if first_part not in file_dict[samplename]:
                        file_dict[samplename][first_part] = {}
                    if read in file_dict[samplename][first_part]:
                        raise Exception(
                                    "Trying to add read (%s) for sample %s multiple times\n%s\n%s" %
                                    (read, samplename, f, file_dict[samplename][first_part][read]))
                    file_dict[samplename][first_part][read] = f
                    dir_files_found += 1
                    log.info("    found: %s" % f)
                except AttributeError:
                    log.debug("Couldn't extract sample name from: %s" % temp_filename)
            if dir_files_found == 0:
                log.warning("No fastq files found in '{}', "
                            "please make sure regex '{}' matches your file names!, and '{}' matches read number".
                            format(d, self.sample_regex, self.read_number_regex))
                exit(1)
            else:
                log.info("{} fastq files found".format(dir_files_found))

        # Validate file pairing for every discovered sample before any size-based exclusion, so a
        # structurally broken sample (e.g. a missing R2) is always surfaced as an error rather than
        # silently dropped because it also happens to be small.
        for sample in file_dict:
            for files in file_dict[sample]:
                if len(file_dict[sample][files]) % 2 != 0:
                    raise ValueError("Uneven number of files found:\n{}".format(str(file_dict[sample][files])))

        # Every sample found must be in --data-json, also the ones --min-file-size excludes below
        if data_json:
            check_samples_in_data_json(file_dict, data_json, self.data_json)

        os.makedirs(self.outdir, exist_ok=True)

        excluded_samples = []
        if self.min_file_size is not None:
            for sample in list(file_dict):
                total_size = sum(
                    os.path.getsize(f)
                    for files in file_dict[sample].values()
                    for f in files.values()
                )
                if total_size < self.min_file_size:
                    log.warning(
                        "Excluding sample {}: total fastq size {} bytes is below --min-file-size {}".format(
                            sample, total_size, self.min_file_size))
                    excluded_samples.append((sample, total_size))
                    del file_dict[sample]
            # Write (or refuse to overwrite) excluded_samples_mqc.tsv before touching samples.tsv/units.tsv,
            # so a pre-existing-file conflict here fails fast without having already modified other outputs,
            # and so the file always exists afterwards -- including when every sample gets excluded below.
            write_excluded_samples_mqc(excluded_samples, self.min_file_size, self.outdir, self.post_file_modifier,
                                       self.force)
            if len(file_dict) == 0:
                log.error("All samples were excluded by --min-file-size {}; nothing left to process.".
                          format(self.min_file_size))
                exit(1)

        result_dict = {}
        if self.validate_run_information:
            log.info("NOTE: fastq file will be parsed until end, could take some time for big files")
        log.info("Processing  found files, extracting run information and validation number of found reads:".format(str(f)))
        for sample in file_dict:
            for files in file_dict[sample]:
                # Pairing is already validated upfront, before size-based exclusion, for every discovered
                # sample -- no need to repeat it here for whatever subset of samples survived that filter.
                for read_number, f in file_dict[sample][files].items():
                    log.info("\t - {} for run information".format(str(f)))
                    machine_id, flowcell, lane_id, barcode = extract_run_information(f,
                                                                                     self.default_barcode,
                                                                                     self.number_of_reads,
                                                                                     self.every_n_reads,
                                                                                     self.occurrences_warning_th,
                                                                                     self.validate_run_information,
                                                                                     self.ask_for_input)
                    no_index_counter = 0
                    if sample in result_dict:
                        if flowcell in result_dict[sample]:
                            if barcode in result_dict[sample][flowcell]:
                                if lane_id in result_dict[sample][flowcell][barcode]:
                                    if 'reads' in result_dict[sample][flowcell][barcode][lane_id]:
                                        if read_number in result_dict[sample][flowcell][barcode][lane_id]['reads']:
                                            dup_file = result_dict[sample][flowcell][barcode][lane_id]['reads'][read_number]
                                            raise ValueError("sample, flowcell, lane and read number combination "
                                                             "found multiple times: sample {}"
                                                             " flowcell {} barcode {} lane {} read {}:\n - {}".
                                                             format(sample,
                                                                    flowcell,
                                                                    barcode,
                                                                    lane_id,
                                                                    read_number,
                                                                    "\n - ".join([f, dup_file])))
                                        else:
                                            result_dict[sample][flowcell][barcode][lane_id]['reads'][read_number] = f
                                    else:
                                        result_dict[sample][flowcell][barcode][lane_id]['reads'] = {read_number: f}
                                        result_dict[sample][flowcell][barcode][lane_id]['machine'] = machine_id
                                        result_dict[sample][flowcell][barcode][lane_id]['barcode'] = barcode
                                else:
                                    result_dict[sample][flowcell][barcode][lane_id] = {'reads': {read_number: f},
                                                                                       'machine': machine_id,
                                                                                       'barcode': barcode}
                            else:
                                result_dict[sample][flowcell][barcode] = {lane_id: {'reads': {read_number: f},
                                                                                    'machine': machine_id,
                                                                                    'barcode': barcode}}
                        else:
                            result_dict[sample][flowcell] = {barcode: {lane_id: {'reads': {read_number: f},
                                                                                 'machine': machine_id,
                                                                                 'barcode': barcode}}}
                    else:
                        result_dict[sample] = {flowcell: {barcode: {lane_id: {'reads': {read_number: f},
                                                                              'machine': machine_id,
                                                                              'barcode': barcode}}}}

        samples_file_name = _output_path(self.outdir, "samples", self.post_file_modifier)
        if os.path.isfile(samples_file_name):
            if not self.force:
                log.warn("File exists {} and force wasn't used".format(samples_file_name))
                exit(1)
            else:
                log.warn("File exists {} overwriting!!!".format(samples_file_name))
        with open(samples_file_name, "w") as output:
            header = ["sample"]
            if data_columns and "samples" in data_columns:
                header += data_columns["samples"].keys()
            elif self.tc is not None:
                header.append('tumor_content')
            output.write("\t".join(header))
            for sample, data in sorted(file_dict.items()):
                row_data = [sample]
                if data_columns and "samples" in data_columns:
                    for _, value in data_columns['samples'].items():
                        row_data.append(extract_value(value[1][2:], value[0], data_json['samples'][sample]))
                elif self.tc is not None:
                    row_data.append(self.tc)
                output.write("\n{}".format("\t".join(map(lambda x: str(x), row_data))))
        units_file_name = _output_path(self.outdir, "units", self.post_file_modifier)
        if os.path.isfile(units_file_name):
            if not self.force:
                log.warn("File exists {} and force wasn't used".format(units_file_name))
                exit(1)
            else:
                log.warn("File exists {} overwriting!!!".format(units_file_name))

        with open(units_file_name, "w") as output:
            extra_header_columns = []
            if 'units' in data_columns:
                extra_header_columns = list(data_columns['units'].keys())
                if 'type' in extra_header_columns:
                    extra_header_columns.remove("type")
                if 'platform' in extra_header_columns:
                    extra_header_columns.remove("platform")
                if 'adapter' in extra_header_columns:
                    extra_header_columns.remove("adapter")
            output.write("\t".join(["sample", "type", "platform", "barcode", "machine",
                                    "flowcell", "lane", "fastq1", "fastq2", "adapter"] + extra_header_columns))
            for sample in sorted(result_dict):
                for flowcell in sorted(result_dict[sample]):
                    for barcode in sorted(result_dict[sample][flowcell]):
                        for lane, data in sorted(result_dict[sample][flowcell][barcode].items()):
                            if len(data['reads'].keys()) != 2:
                                raise ValueError("Incorrect number of fastq-files: {}:\n - {}".format(
                                    len(data['reads'].keys()), "\n - ".join(
                                        "{}: {}".format(k, data['reads'][k]) for k in data['reads'])))
                            sample_type = self.sample_type
                            s_type = sample_type
                            s_platform = self.platform
                            s_adapters = self.adapters
                            extra_data = []
                            if data_json and 'units' in data_columns:
                                extra_columns = list(data_columns['units'].keys())
                                if 'type' in extra_columns:
                                    value = data_columns['units']['type']
                                    s_type = extract_value(value[1][2:], value[0], data_json['samples'][sample])
                                    extra_columns.remove('type')
                                if 'platform' in extra_columns:
                                    value = data_columns['units']['platform']
                                    s_platform = extract_value(value[1][2:], value[0], data_json['samples'][sample])
                                    extra_columns.remove('platform')
                                if 'adapter' in extra_columns:
                                    value = data_columns['units']['adapter']
                                    extra_columns.remove('adapter')
                                    s_adapters = extract_value(value[1][2:], value[0], data_json['samples'][sample])
                                for column in extra_columns:
                                    value = data_columns['units'][column]
                                    extra_data.append(extract_value(value[1][2:], value[0], data_json['samples'][sample]))
                            elif self.tc:
                                header.append('tumor_content')

                            output.write("\n"+"\t".join([sample,
                                                         s_type,
                                                         s_platform,
                                                         data['barcode'],
                                                         data['machine'],
                                                         flowcell,
                                                         "L" + lane.rjust(3, '0'),
                                                         str(data['reads']["1"]),
                                                         str(data['reads']["2"]),
                                                         s_adapters] + extra_data))


def _output_path(outdir, prefix, post_file_modifier=None, suffix=".tsv"):
    """
    Path of an output file inside outdir: <prefix>[_<post_file_modifier>]<suffix>,
    e.g. samples.tsv, units_run1.tsv or excluded_samples_run1_mqc.tsv.
    """
    name = prefix if post_file_modifier is None else "{}_{}".format(prefix, post_file_modifier)
    return os.path.join(outdir, name + suffix)


def check_samples_in_data_json(samples, data_json, data_json_path):
    """
    Exit if any sample found in the input files has no entry under "samples" in --data-json. A missing
    sample usually means a stray file or a sample name mismatch, so no defaults are used for it.
    """
    missing = sorted(set(samples) - set(data_json.get("samples", {})))
    if missing:
        log.error("{} has no entry under 'samples' for: {}. Add them to the file or remove their input files.".format(
            data_json_path, ", ".join(missing)))
        exit(1)


def write_excluded_samples_mqc(excluded_samples, min_file_size, outdir, post_file_modifier=None, force=False):
    """
    Writes a MultiQC custom-content file listing samples excluded by --min-file-size, shared by
    CreateInputFiles (fastq, size summed per sample) and CreateLongReadInputFiles (BAM, same idea).
    Always writes the file (header-only if excluded_samples is empty) so its presence doesn't itself
    signal anything -- only its content does.

    :param excluded_samples: list of (sample, total_size_bytes) tuples
    :param min_file_size: the --min-file-size threshold that was in effect
    :param outdir: existing directory where the file is written
    :param post_file_modifier: optional string appended to the output filename, matches samples.tsv/units.tsv
    :param force: overwrite an existing file instead of refusing
    """
    excluded_samples_file_name = _output_path(outdir, "excluded_samples", post_file_modifier, "_mqc.tsv")
    if os.path.isfile(excluded_samples_file_name):
        if not force:
            log.warning("File exists {} and force wasn't used".format(excluded_samples_file_name))
            exit(1)
        else:
            log.warning("File exists {} overwriting!!!".format(excluded_samples_file_name))
    with open(excluded_samples_file_name, "w") as output:
        # Note: "reason" is a non-numeric column, kept deliberately -- MultiQC's custom-content
        # parser silently overrides an explicit "plot_type: table" with a bar plot when every
        # data column is numeric, so this is required for the table to render as intended, not
        # just descriptive. Verified against a real MultiQC run, not assumed.
        output.write(
            "# excluded_samples:\n"
            '#   description: "Samples excluded by create-input-files because their total input file size '
            'was below --min-file-size"\n'
            "#   format: tsv\n"
            "#   headers:\n"
            "#     reason:\n"
            '#       description: "why the sample was excluded"\n'
            '#       title: "reason"\n'
            "#     total_bytes:\n"
            '#       description: "total size, in bytes, of all input files found for this sample"\n'
            '#       title: "total input bytes"\n'
            "#     min_file_size:\n"
            '#       description: "the --min-file-size threshold that was in effect"\n'
            '#       title: "min file size"\n'
            "#   id: excluded_samples_table\n"
            '#   parent_description: "Samples excluded before the pipeline started due to insufficient data"\n'
            "#   parent_id: excluded_samples_section\n"
            '#   parent_name: "Excluded samples"\n'
            "#   pconfig:\n"
            '#     namespace: "Cust Data"\n'
            "#   plot_type: table\n"
            '#   section_name: "Excluded samples"\n'
            "Sample\treason\ttotal_bytes\tmin_file_size\n"
        )
        rows = [
            "{}\ttoo_small\t{}\t{}".format(sample, total_size, min_file_size)
            for sample, total_size in sorted(excluded_samples)
        ]
        if rows:
            output.write("\n".join(rows))
            output.write("\n")


class CreateLongReadInputFiles(object):
    """Creates a hydra-genetics input files samples.tsv and units.tsv from
    unmapped BAM files containing long read sequence data.
    Args:
        directories (str): Path to dir that should be search.
        outdir (str): Path to the local output directory.
    """
    def __init__(self,
                 directory,
                 outdir=None,
                 post_file_modifier=None,
                 platform="ONT",
                 sample_type="N",
                 adapters=None,
                 data_json=None,
                 data_columns=None,
                 tc=None,
                 force=False,
                 default_barcode=None,
                 min_file_size=None):
        self.directory = directory
        self.outdir = outdir
        self.post_file_modifier = post_file_modifier
        self.platform = platform
        self.sample_type = sample_type
        self.adapters = adapters
        self.data_json = data_json
        self.data_columns = data_columns
        self.tc = tc
        self.force = force
        self.default_barcode = default_barcode
        self.min_file_size = min_file_size

        if not self.outdir:
            self.outdir = os.getcwd()

    def init(self):
        """Creates the hydra_genetics input files."""
        log.info("Searching for BAM-files:")
        data_json = {}
        data_columns = {}
        if self.data_json and self.data_columns:
            data_json = json.load(open(self.data_json))
            data_columns = json.load(open(self.data_columns))
            if 'units' in data_columns:
                data_columns['units'] = dict(map(lambda v: (v.split(":")[0].split(".")[-1],
                                                            (v.split(":")[1], v.split(":")[0].split("."))),
                                                 data_columns['units']))
            if 'samples' in data_columns:
                data_columns['samples'] = dict(map(lambda v: (v.split(":")[0].split(".")[-1],
                                                              (v.split(":")[1], v.split(":")[0].split('.'))),
                                                   data_columns['samples']))
        elif self.data_json or self.data_columns:
            log.error("Both --data-json and --data-columns need to be "
                      "specified at the same time, not only one of them.")
            exit(1)

        # --data-columns "units" entries are resolved per BAM file. "type", "platform" and "adapter"
        # replace the command line values, every other entry becomes an extra column.
        unit_columns = data_columns.get("units", {}) if data_json else {}
        extra_unit_columns = [c for c in unit_columns if c not in ("type", "platform", "adapter")]

        # Columns in output order
        units_dict = {"sample": [], "type": [], "platform": [], "machine": [], "processing_unit": []}
        if self.platform == "ONT":
            units_dict["run_id"] = []
        units_dict["barcode"] = []
        units_dict["methylation"] = []
        if self.platform == "ONT":
            units_dict["basecalling_model"] = []
        units_dict["bam"] = []
        if self.adapters is not None or "adapter" in unit_columns:
            units_dict["adapter"] = []
        clashing_columns = [c for c in extra_unit_columns if c in units_dict]
        if clashing_columns:
            log.error(f"--data-columns units {clashing_columns} clash with columns that are read from the BAM files")
            exit(1)
        for column in extra_unit_columns:
            units_dict[column] = []

        file_list = []
        for d in self.directory:
            # units.tsv is written to --outdir, so input paths must not depend on the current directory
            d = os.path.abspath(d)
            dir_files_found = 0
            log.info(f"Dir: {d}")
            for f in glob.glob(f"{d}/**/*.bam", recursive=True):
                if "unclassified" in f or "unassigned" in f:
                    continue
                file_list.append(f)
                dir_files_found += 1
                log.info(f"    found: {f}")
            if dir_files_found == 0:
                log.warning(f"No BAM files found in '{d}' ")
                exit(1)
            else:
                log.info(f"{dir_files_found} BAM files found")

        log.info("Processing found BAM files, extracting run information:")
        rg_dicts = []
        for bam_file in file_list:
            log.info(f"\t - {bam_file} for run information")
            rg_dicts.append(extract_bam_information(bam_file, self.default_barcode, self.platform))

        # Every sample found must be in --data-json, also the ones --min-file-size excludes below
        if data_json:
            check_samples_in_data_json([rg_dict["sample"] for rg_dict in rg_dicts], data_json, self.data_json)

        for bam_file, rg_dict in zip(file_list, rg_dicts):
            sample = rg_dict["sample"]
            values = {column: extract_value(path[2:], default, data_json["samples"][sample])
                      for column, (default, path) in unit_columns.items()}

            # The platform must match the PL tag of the BAM file, which extract_bam_information has checked
            platform = values.get("platform", self.platform)
            if platform != self.platform:
                log.error(f"--data-json sets platform '{platform}' for sample {sample}, "
                          f"but {bam_file} has platform {self.platform}")
                exit(1)

            units_dict["sample"].append(sample)
            units_dict["type"].append(values.get("type", self.sample_type))
            units_dict["platform"].append(platform)
            units_dict["machine"].append(rg_dict["machine"])
            units_dict["processing_unit"].append(rg_dict["pu"])
            units_dict["barcode"].append(rg_dict["barcode"])
            units_dict["methylation"].append(rg_dict["methylation"])
            if self.platform == "ONT":
                units_dict["run_id"].append(rg_dict["run_id"])
                units_dict["basecalling_model"].append(rg_dict["basecalling_model"])
            units_dict["bam"].append(bam_file)
            if "adapter" in units_dict:
                units_dict["adapter"].append(values.get("adapter", self.adapters))
            for column in extra_unit_columns:
                units_dict[column].append(values[column])

        units_df = pd.DataFrame(units_dict)

        os.makedirs(self.outdir, exist_ok=True)

        excluded_samples = []
        if self.min_file_size is not None:
            total_size_by_sample = units_df["bam"].map(os.path.getsize).groupby(units_df["sample"]).sum()
            excluded = total_size_by_sample[total_size_by_sample < self.min_file_size]
            for sample, total_size in excluded.items():
                log.warning(
                    "Excluding sample {}: total bam size {} bytes is below --min-file-size {}".format(
                        sample, total_size, self.min_file_size))
                excluded_samples.append((sample, int(total_size)))
            if len(excluded) > 0:
                units_df = units_df[~units_df["sample"].isin(excluded.index)].reset_index(drop=True)
            # Write (or refuse to overwrite) excluded_samples_mqc.tsv before touching samples.tsv/units.tsv,
            # so a pre-existing-file conflict here fails fast without having already modified other outputs,
            # and so the file always exists afterwards -- including when every sample gets excluded below.
            write_excluded_samples_mqc(excluded_samples, self.min_file_size, self.outdir, self.post_file_modifier,
                                       self.force)
            if units_df.empty:
                log.error("All samples were excluded by --min-file-size {}; nothing left to process.".
                          format(self.min_file_size))
                exit(1)

        # Check for duplicated rows which indicate bam files with the same read group info
        # This triggers a warning that these bam files with the same could be merged
        if self.platform == 'ONT':
            cols_to_check = ["sample", "type", "run_id", "platform", "machine",
                             "processing_unit", "barcode"]
        else:
            cols_to_check = ["sample", "type", "platform", "machine",
                             "processing_unit", "barcode"]
        if units_df[cols_to_check].duplicated().any():
            log.warning("The RG information is the same in multiple BAM files. "
                        "Consider merging bam files with the same read groups")

        samples_file_name = _output_path(self.outdir, "samples", self.post_file_modifier)
        if os.path.isfile(samples_file_name):
            if not self.force:
                log.warning("File exists {} and force wasn't used".format(
                    samples_file_name))
                exit(1)
            else:
                log.warning("File exists {} overwriting!!!".format(
                    samples_file_name))
        samples_series = units_df["sample"].drop_duplicates()
        samples_df = pd.DataFrame(samples_series)

        if data_columns and "samples" in data_columns:
            extra_cols_header = ["sample"] + \
                list(data_columns["samples"].keys())
        elif self.tc is not None:
            samples_df.insert(1, "tumor_content",
                              [self.tc] * samples_df.shape[0])

        if data_columns and "samples" in data_columns:
            all_rows = []
            for sample in samples_series:
                row_data = [sample]
                for _, value in data_columns['samples'].items():
                    row_data.append(extract_value(value[1][2:], value[0],
                                                  data_json['samples'][sample]))
                all_rows.append(row_data)

            extra_cols_df = pd.DataFrame(all_rows, columns=extra_cols_header)
            samples_df = pd.merge(samples_df, extra_cols_df, on="sample",
                                  validate="one_to_one")

        samples_df.sort_values(by="sample", inplace=True)
        samples_df.to_csv(samples_file_name, index=False, sep='\t')

        units_file_name = _output_path(self.outdir, "units", self.post_file_modifier)
        if os.path.isfile(units_file_name):
            if not self.force:
                log.warning("File exists {} and force wasn't used".format(units_file_name))
                exit(1)
            else:
                log.warning("File exists {} overwriting!!!".format(units_file_name))

        units_df.sort_values(by="sample", inplace=True)
        units_df.to_csv(units_file_name, index=False, sep='\t', na_rep='NA')


def extract_value(field, default, data):
    head, *tail = field
    if head not in data:
        return default
    if tail:
        return extract_value(tail, default, data[head])
    else:
        return data[head]


def _require_read_group_tag(read_group_dict, tag, file_path, description):
    """
    Return read_group_dict[tag], or log which read group tag is missing from which BAM file and exit,
    instead of letting a bare KeyError reach the user.
    """
    try:
        return read_group_dict[tag]
    except KeyError:
        log.error(f"The {tag} tag ({description}) is missing from the read group in the BAM header of {file_path}. "
                  f"Tags found: {', '.join(sorted(read_group_dict)) or 'none'}")
        exit(1)


def extract_bam_information(file_path, default_barcode=None, platform="ONT"):

    """
    extract read group information and check for methylation tags
    in the provided BAM file.

    :param file_path: path to BAM file
    :type file_path: string
    :param default_barcode: barcode string used when a barcode can not
    be extracted. Defaults to 'NNNN' if None or empty.
    :type default_barcode: string
    :param: platform: specifies which sequencing platform this is
    :type platform: string

    :return: dictionary with keys sample_id, machine_id, processing_unit_id barcode
    Additional basecalling_model and run_id when platform is ONT
    :rtype: dict
    """

    if not default_barcode:
        default_barcode = "NNNN"

    bam = pysam.AlignmentFile(file_path, "rb", check_sq=False)
    header_dict = bam.header.to_dict()
    if "RG" not in header_dict:
        log.error(f"No read group (RG) found in the BAM header of {file_path}")
        exit(1)
    read_group = header_dict["RG"]
    read_group_num = len(read_group)  # check for for more than one read group in the bam header
    if read_group_num > 1:
        log.warning(f"{read_group_num} read groups found in uBAM {file_path}."
                    "Choosing the first read group for the units.tsv file")

    read_group_dict = read_group[0]

    bam_platform = _require_read_group_tag(read_group_dict, "PL", file_path, "sequencing platform")
    if bam_platform != platform:
        log.error(f"The platform specified in the BAM file is not {platform}!")
        exit(1)

    pu = _require_read_group_tag(read_group_dict, "PU", file_path, "platform unit")

    try:  # PM tag not in some older pacbio BAM files
        machine_id = read_group_dict["PM"]
    except KeyError:
        machine_id = "NA"

    if platform == "ONT":
        # DS holds space separated key=value pairs, only ONT needs basecall_model and runid from it
        read_group_description = {}
        for desc in _require_read_group_tag(read_group_dict, "DS", file_path, "description").split(' '):
            key, separator, value = desc.partition("=")
            if separator:
                read_group_description[key] = value
        for key in ["basecall_model", "runid"]:
            if not read_group_description.get(key):
                log.error(f"'{key}' is missing, has no '=' or has an empty value in the DS tag of the read group "
                          f"in the BAM header of {file_path}")
                exit(1)
        basecall_model = read_group_description["basecall_model"]
        run_id = read_group_description["runid"]

    try:
        barcode = read_group_dict["BC"]
    except KeyError:
        barcode = default_barcode

    # A demultiplexed ONT bam will have the sample id in the al tag
    # if a sample sheet with barcode alias was used during
    # basecalling and demultiplexing. Otherwise
    # the SM tag which lists the barcode id will be used.
    # If none of these tags are present, the LB tag will be used as a last resort
    if platform == "ONT":
        try:
            sample_id = read_group_dict["al"]
        except KeyError:
            try:
                sample_id = read_group_dict["SM"]
            except KeyError:
                sample_id = _require_read_group_tag(read_group_dict, "LB", file_path,
                                                    "library, used as sample id since al and SM are missing")
    else:
        try:
            sample_id = read_group_dict["SM"]
        except KeyError:
            sample_id = _require_read_group_tag(read_group_dict, "LB", file_path, "library, used as sample id since SM is missing")

    # check first read for methylation tags
    methylation_tags = 'No'
    first_read = list(bam.head(1))
    if not first_read:
        log.warning(f"No reads found in {file_path}, methylation is set to 'No'")
    for read in first_read:
        if read.has_tag('MM') and read.has_tag('ML'):
            methylation_tags = 'Yes'

    rg_dict = {"sample": sample_id, "machine": machine_id,
               "pu": pu, "barcode": barcode,
               "methylation": methylation_tags}

    if platform == "ONT":
        rg_dict["basecalling_model"] = basecall_model
        rg_dict["run_id"] = run_id

    return rg_dict


def extract_run_information(file_path, default_barcode=None, number_of_reads=200, every_n_reads=1000, warning_threshold=0.9,
                            compare_first_and_last_read=False, ask_for_input=False):
    """
    extract information from provided fastq.gz file and creates a consensus create_barcode

    :param file_path: path to fastq.gz file
    :type file_path: string
    :param default_barcode: barcode string used when a barcode can not be extracted
    :type default_barcode: string
    :param number_of_reads: number of reads that will be used to create consensus barcode
    :type number_of_reads: integer
    :param: warning_threshold: raise a warning for char with lower occurrence than this value
    :type warning_threshold: float
    :param compare_first_and_last_read: compare first read with last read to detect merged lanes or flowcells

    :return: (machine_id, flowcell_id, lane, consensus_barcode)
    :rtype: tuple
    """

    def extract_barcode(line):
        """
        extract barcode from read name

        :param line: readname, ex @A00687:159:HLCNMDRXY:1:2101:2320:1000:GCC+AGG 1:N:0:CGCTCTAT+TTGCAACG
        :type line: string

        :return: barcode from read name
        :rtype: string
        """
        return re.sub('[12/]+$', '', line.decode("utf-8").split(":")[-1])

    def count_bases(data, barcode, length):
        """
        iterate over barcode and increase data counter

        :param data: data structure representing each position in the barcode,
                     ex [[{'A': 0, 'C': 0, 'G': 0, 'T': 0, 'N': 0, '+': 0} ...]
        :typa data: list of dicts
        :param barcode: barcode added to data structure, ex ACGT+GTCA
        :type barcode: string
        :param length: length of barcode

        :return: updated version of data structure
        :rtype: list of dicts
        """
        for i in range(length):
            if barcode[i] == 'A':
                data[i]['A'] += 1
            elif barcode[i] == 'C':
                data[i]['C'] += 1
            elif barcode[i] == 'G':
                data[i]['G'] += 1
            elif barcode[i] == 'T':
                data[i]['T'] += 1
            elif barcode[i] == 'N':
                data[i]['N'] += 1
            elif barcode[i] == '+':
                data[i]['+'] += 1
        return data

    def extract_run_informatio(line):
        """
        extract information from read name

        :param line: read name, ex @A00687:159:HLCNMDRXY:1:2101:2320:1000:GCC+AGG 1:N:0:CGCTCTAT+TTGCAACG
        :return tuple with (machine_id, flowcell_id, lane)
        :rtype: tuple
        """
        columns = line.decode("utf-8").split(":")
        return (columns[0], columns[2], columns[3])

    def create_barcode(data, length, number_of_reads, warning_threshold=0.9):
        """
        from data a barcode will be generated. Warnings will be raised for consensus chars that have a lower occurrence than
        the provided threshold.

        :param data: data structure representing each position in the barcode,
                     ex [[{'A': 0, 'C': 0, 'G': 0, 'T': 0, 'N': 0, '+': 0} ...]
        :typa data: list of dicts
        :param length: length of barcode
        :type length: integer
        :param number_of_reads: number of reads that have been use to create data
        :type number_of_reads: integer
        :param: warning_threshold: raise a warning for char with lower occurrence than this value
        :type warning_threshold: float

        :return: consensus barcode
        :rtype: string
        """
        barcode = ""
        for i in range(length):
            max_base = max(data[i], key=data[i].get)
            if list(data[i].values()).count(data[i][max_base]) > 1:
                raise Exception("Multiple bases with same occurrence: {}. UNABLE to handle, exiting!".format(data[i]))
            max_base_n = data[i][max_base]
            if max_base_n / number_of_reads < warning_threshold:
                logging.warning('Consensus base {} occurrence {:.1%} at position {} in barcode, file {}'.
                                format(max_base, max_base_n / number_of_reads, i, file_path))
            barcode += max_base
        return barcode

    def ask_user_for_input(message, question):
        """
        Function used to ask user for input, retries once if no input is given.
        """
        counter = 2
        user_input = ''
        print(message)
        while counter > 0 and len(user_input) == 0:
            user_input = input(question).rstrip()
            counter -= 1
        if len(user_input) == 0:
            raise Exception("No input entered!!!")
        if '_' in user_input:
            logging.warning("Replacing all occurrences of '_' with '-' in {}".format(user_input))
            user_input = user_input.replace("_", "-")
        return user_input

    def skip_read_information(reader_it):
        """
        used to skip read sequence and quality lines
        """
        next(reader_it)
        next(reader_it)
        next(reader_it)

    with gzip.open(file_path, "rb") as reader:
        counter = number_of_reads
        every = every_n_reads  # only look at every n read
        reader_it = iter(reader)
        # Parse first read
        line = next(reader_it).rstrip()
        # Extract machine id, flowcell and lane
        machine_id, flowcell_id, lane = extract_run_informatio(line)
        barcode = extract_barcode(line)
        if not re.match('^[A-Z-+]+$', barcode):
            if default_barcode is not None:
                return (machine_id, flowcell_id, lane, default_barcode)
            else:
                raise Exception("Undable to extract barcode from read name and no default barcode specified")
        skip_read_information(reader_it)
        counter -= 1
        length = len(barcode)
        # data structure used to store counts for each barcode
        data = [{'A': 0, 'C': 0, 'G': 0, 'T': 0, 'N': 0, '+': 0} for i in range(length)]
        data = count_bases(data, barcode, length)
        last_read = line
        for line in reader_it:
            if every == 0:
                every = every_n_reads
                line = line.rstrip()
                last_read = line
                data = count_bases(data, extract_barcode(line), length)
                skip_read_information(reader_it)
                counter -= 1
                if counter == 0:
                    break
                continue
            else:
                line = line.rstrip()
                last_read = line
                skip_read_information(reader_it)
                every -= 1
        if counter > 0:
            logging.warning("Could only select {} reads of {} from fastq file {} for evaluation!".
                            format(number_of_reads - counter, number_of_reads, file_path))
        if compare_first_and_last_read:
            if counter == 0:
                for last_read in reader_it:
                    skip_read_information(reader_it)
            data = count_bases(data, extract_barcode(last_read), length)
            last_machine_id, last_flowcell_id, last_lane = extract_run_informatio(last_read)
            if last_machine_id != machine_id:
                if ask_for_input:
                    last_machine_id = ask_user_for_input("Multiple machines found in fastq file, {} and {}\n".
                                                         format(last_machine_id, machine_id),
                                                         "Enter machine id that should be used:")
                else:
                    raise Exception("Multiple machines found in fastq file, {} and {}".format(last_machine_id, machine_id))
            if last_flowcell_id != flowcell_id:
                if ask_for_input:
                    last_flowcell_id = ask_user_for_input("Multiple flowcells found in fastq file, {} and {}".
                                                          format(last_flowcell_id, flowcell_id),
                                                          "Enter flowcell id that should be used:")
                else:
                    raise Exception("Multiple flowcells found in fastq file, {} and {}".format(last_flowcell_id, flowcell_id))
            if last_lane != lane:
                logging.warning("First read and last read have different lane numbers {} vs {}, lane will be set to 0!".
                                format(last_lane, lane))
            return (last_machine_id, last_flowcell_id, "0", create_barcode(data, length, number_of_reads - counter, warning_threshold))
        return (machine_id, flowcell_id, lane, create_barcode(data, length, number_of_reads - counter, warning_threshold))
