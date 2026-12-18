
import click
import logging
import os
import re
import sys

import hydra_genetics.utils
from hydra_genetics.commands.prep_pipeline_env import environment
from hydra_genetics.commands.references import references
from hydra_genetics.commands.create import (
    DEFAULT_MIN_SNAKEMAKE_VERSION,
    PipelineCreate,
    RuleCreate,
    CreateInputFiles,
    CreateLongReadInputFiles,
    check_min_snakemake_version,
    _output_path,
)
import rich.console
import rich.logging
import rich.traceback


# Set up logging as the root logger
# Submodules should all traverse back to this
log = logging.getLogger()


def rich_force_colors():
    """
    Check if any environment variables are set to force Rich to use coloured output
    """
    if os.getenv("GITHUB_ACTIONS") or os.getenv("FORCE_COLOR") or os.getenv("PY_COLORS"):
        return True
    return None


def run():
    # Set up rich stderr console
    stderr = rich.console.Console(stderr=True, force_terminal=rich_force_colors())

    # Set up the rich traceback
    rich.traceback.install(console=stderr, width=200, word_wrap=True, extra_lines=1)

    stderr.print("\u001b[36m" + r'  _  _  _  _  ____  ____   __         ___  ____  __ _  ____  ____  __  ___  ____ ',
                 highlight=False)
    stderr.print("\u001b[36m" + r' / )( \( \/ )(    \(  _ \ / _\  ___  / __)(  __)(  ( \(  __)(_  _)(  )/ __)/ ___) ',
                 highlight=False)
    stderr.print("\u001b[36m" + r' ) __ ( )  /  ) D ( )   //    \(___)( (_ \ ) _) /    / ) _)   )(   )(( (__ \___ \ ',
                 highlight=False)
    stderr.print("\u001b[36m" + r' \_)(_/(__/  (____/(__\_)\_/\_/      \___/(____)\_)__)(____) (__) (__)\___)(____/ ',
                 highlight=False)
    stderr.print("\u001b[36m hydra-core/tools version {}\033[0m\n\n".format(hydra_genetics.__version__), highlight=False)

    cli()


# help_option_names is inherited by every subcommand and subgroup, so -h works everywhere
@click.group(help="CLI tool to prepare and initialize snakemake projects", context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(hydra_genetics.__version__, "-V", "--version", prog_name="hydra-genetics")
@click.option("--verbose", is_flag=True, default=False, help="Print verbose output to the console.")
@click.option("-l", "--log-file", help="Save a verbose log to a file.", metavar="<filename>")
@click.option('--debug/--no-debug', default=False)
def cli(verbose, log_file, debug):
    loglevel = logging.WARNING
    if debug:
        loglevel = logging.DEBUG
    elif verbose:
        loglevel = logging.INFO

    logging.basicConfig(level=loglevel)
    log.setLevel(loglevel)
    log.handlers.clear()
    log.addHandler(
        rich.logging.RichHandler(
            level=loglevel,
            console=rich.console.Console(stderr=True, force_terminal=rich_force_colors()),
            show_time=False,
            markup=True,
        )
    )
    log.propagate = False

    if log_file:
        log_fh = logging.FileHandler(log_file, encoding="utf-8")
        log_fh.setLevel(logging.DEBUG)
        log_fh.setFormatter(logging.Formatter("[%(asctime)s] %(name)-20s [%(levelname)-7s]  %(message)s"))
        log.addHandler(log_fh)


def validate_wf_name_prompt(ctx, opts, value):
    """Force the workflow name to meet the hydra-core requirements"""
    if not re.match(r"^[a-z][a-z0-9_]+$", value):
        click.echo("Invalid workflow name: must be lowercase without punctuation.")
        value = click.prompt(opts.prompt)
        return validate_wf_name_prompt(ctx, opts, value)
    return value


def validate_min_snakemake_version(ctx, opts, value):
    """Reject a min snakemake version that can not be written to the pipeline requirements"""
    try:
        check_min_snakemake_version(value)
    except ValueError as e:
        raise click.BadParameter(str(e))
    return value


def validate_rule_name_prompt(ctx, opts, value):
    """Force the rule name to meet the hydra-core requirements"""
    if value is not None and not re.match(r"^[a-z0-9_]+$", value):
        click.echo("Invalid command/tool formatting: only lowercase letters, digits and '_' are allowed.")
        value = click.prompt(opts.prompt)
        return validate_rule_name_prompt(ctx, opts, value)
    return value


@cli.command(short_help="create bare-bones project, pipeline or module", context_settings={'show_default': True})
@click.option(
    "-n",
    "--name",
    prompt="Workflow Name",
    required=True,
    callback=validate_wf_name_prompt,
    type=str,
    help="The name of your new pipeline",
)
@click.option("-d", "--description", prompt=True, required=True, type=str, help="A short description of your pipeline")
@click.option("-a", "--author", prompt=True, required=True, type=str, help="Name of the main author(s)")
@click.option("-e", "--email", prompt=True, required=True, type=str, help="E-mail(s) of the main author(s)")
@click.option("--version", type=str, default="0.0.1", help="The initial version number to use")
@click.option(
    "--min-snakemake-version",
    type=str,
    default=DEFAULT_MIN_SNAKEMAKE_VERSION,
    callback=validate_min_snakemake_version,
    help="Min snakemake version, the pipeline will require snakemake >= this version and < the next major version. "
    f"Must have the same major version as the default {DEFAULT_MIN_SNAKEMAKE_VERSION}",
)
@click.option("-g", "--git-user", prompt=True, required=True, help="User name of main git user(s)")
@click.option("--no-git", is_flag=True, default=False, help="Do not create git repo")
@click.option("-f", "--force", is_flag=True, default=False, help="Overwrite output directory if it already exists")
@click.option("-o", "--outdir", type=str, help="Output directory for new pipeline (default: pipeline name)")
def create_pipeline(name, description, author, email, version, min_snakemake_version, git_user, no_git, force, outdir):
    pipeline = PipelineCreate(name, description, author, email, version, min_snakemake_version, git_user, no_git, force, outdir)
    pipeline.init_pipeline()
    click.echo(f"Created pipeline '{pipeline.short_name}' in {pipeline.outdir}", err=True)


@cli.command(short_help="add rule to project", context_settings={'show_default': True})
@click.option(
    "-c",
    "--command",
    prompt="command name/rule name",
    required=True,
    callback=validate_rule_name_prompt,
    type=str,
    help="command that will be run, will be used to name the rule (with --script it is the full rule name)",
)
@click.option(
    "-t",
    "--tool",
    required=False,
    callback=validate_rule_name_prompt,
    type=str,
    default=None,
    help="tool that will be used to run the command, if provided it will be used during the naming of the "
         "rule, e.g., samtools, optional. With --script it only selects the .smk file and is not added to the rule name",
)
@click.option(
    "-m",
    "--module",
    prompt="name of module/workflow",
    required=True,
    callback=validate_wf_name_prompt,
    type=str,
    help="name of the module/pipeline where the rule will be added. Expected folder structure is "
         "module_name_or_pipeline/workflow/, the rule will be added to a subfolder named rules, "
         "env.yaml to a subfolder named envs.")
@click.option(
        "-a",
        "--author",
        prompt=True,
        required=True,
        type=str,
        help="Name of the main author(s)")
@click.option(
        "-e",
        "--email",
        prompt=True,
        required=True,
        type=str,
        help="E-mail(s) of the main author(s)")
@click.option(
        "-o",
        "--outdir",
        type=str,
        help="Output directory where the module is located (default: current dir)")
@click.option(
        "--script",
        is_flag=True,
        default=False,
        help="create a rule that runs a Python script: the rule is named after --command, --tool (if given) only "
             "selects the .smk file, and stub workflow/scripts/<command>.py and test_<command>.py are created")
def create_rule(command, tool, module, author, email, outdir, script):
    rule = RuleCreate(command, module, author, email, tool, outdir, script)
    rule.init_rule()
    click.echo(f"Created rule '{rule.name}' in module '{module}'", err=True)


def default_adapter(platform):
    if platform not in ['PACBIO', 'ONT']:
        return "AGATCGGAAGAGCACACGTCTGAACTCCAGTCA,AGATCGGAAGAGCGTCGTGTAGGGAAAGAGTGT"
    else:
        return None


@cli.command(short_help="create input-files, samples.tsv and units.tsv", context_settings={'show_default': True})
@click.option(
    "-d",
    "--directory",
    multiple=True,
    prompt="directory/directories",
    required=True,
    type=str,
    help="path to dir where fastq-files should be looked for when platform is Illumina. "
    "Path to unmapped BAM files when platform is ONT or PACBIO")
@click.option(
        "-o",
        "--outdir",
        type=str,
        help="Output directory for the generated files (default: current dir)")
@click.option(
        "-p",
        "--platform",
        required=True,
        type=str,
        help="Sequence platform that the data originate from, e.g., nextseq, miseq, Illumina. "
        "For long read it needs to be PACBIO or ONT.")
@click.option(
        "-t",
        "--sample-type",
        type=str,
        help="Sample type, N|T|R, default T",
        default="T")
@click.option(
        "-s",
        "--sample-regex",
        type=str,
        help="Regex used to find fastq files and to extract sample from filename, default '([A-Za-z0-9-]+)_.+\\.fastq.gz'",
        default=r"([A-Za-z0-9-]+)_.+\.fastq.gz")
@click.option(
        "-n",
        "--read-number-regex",
        type=str,
        help="Regex used to extract read number from filename (note only number value), default '_R([12]{1})_'",
        default="_R([12]{1})_")
@click.option(
        "-a",
        "--adapters",
        type=str,
        help="adapter sequence, comma separated, default: the Illumina TruSeq adapters for Illumina, none for PACBIO/ONT",
        default=lambda: default_adapter(click.get_current_context().params.get("platform", 'Illumina')))
@click.option(
        "--post-file-modifier",
        type=str,
        help="add string to output files",
        default=None)
@click.option(
        "-f",
        "--force",
        help="overwrite existing files",
        is_flag=True)
@click.option(
        "-b",
        "--default-barcode",
        help="default barcode value that should be used when the fastq files are missing barcode information in their header, "
             "if not set the tool will fail if barcode can not be extracted",
        type=str,
        default=None)
@click.option(
        "--tc",
        help="tumor content",
        type=float,
        default=None)
@click.option(
        "--data-json",
        help="json file with data that should be added to samples/units tsv files",
        type=str,
        default=None)
@click.option(
        "--data-columns",
        help="json file specifying which data should be added as columns to samples/units tsv files",
        type=str,
        default=None)
@click.option(
        "--validate",
        help="see if fastq contain multiple runs/lanes by comparing first and last "
             "read. Note: this will take time since the whole file needs to be parsed.",
        is_flag=True)
@click.option(
        "--ask",
        help="ask for user input when inconsistent machine id or flow cell id are found, only asked when --validate is set.",
        is_flag=True)
@click.option(
        "--th",
        help="if the occurrence of a consensus base in the barcode is below this value a warning will be printed",
        type=float,
        default=0.9)
@click.option(
        "--nreads",
        help="number of reads that will be used to generate consensus barcode.",
        type=int,
        default=200)
@click.option(
        "--every",
        help="select every N reads for validation.",
        type=int,
        default=1000)
@click.option(
        "--min-file-size",
        help="minimum total input file size on disk, in bytes, summed per sample (compressed fastq.gz files "
             "for Illumina, BAM files for PACBIO/ONT) for a sample to be included in samples.tsv/units.tsv. "
             "Samples below this are left out and instead listed, with their observed size, in "
             "excluded_samples_mqc.tsv (a MultiQC custom-content file; always written, header-only if nothing "
             "was excluded) so they are visibly flagged rather than silently missing. "
             "Default: disabled, matches previous behaviour.",
        type=int,
        default=None)
def create_input_files(directory, outdir, post_file_modifier, platform, sample_type,
                       sample_regex, read_number_regex, adapters, data_json, data_columns,
                       tc, force, default_barcode, validate, ask, th, nreads, every, min_file_size):
    """Create samples.tsv and units.tsv for the selected sequencing platform.

    min_file_size optionally excludes samples whose total input file size in
    bytes (summed fastq.gz for short reads, summed BAM for PACBIO/ONT) is
    below the threshold, and enables the excluded_samples_mqc.tsv MultiQC
    report. Supported for all platforms.
    """
    if platform in ['PACBIO', 'ONT']:
        input_files = CreateLongReadInputFiles(directory, outdir, post_file_modifier, platform, sample_type,
                                               adapters, data_json, data_columns, tc, force, default_barcode,
                                               min_file_size)
    else:
        input_files = CreateInputFiles(directory, outdir, post_file_modifier, platform, sample_type,
                                       sample_regex, read_number_regex, adapters, data_json, data_columns,
                                       tc, force, default_barcode, validate, ask, th, nreads, every, min_file_size)
    input_files.init()
    for name in ["samples", "units"]:
        click.echo(f"Created {_output_path(input_files.outdir, name, post_file_modifier)}", err=True)


cli.add_command(references)

cli.add_command(environment)

if __name__ == "__main__":
    run()
