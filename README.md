# <img src="images/hydragenetics.png" width=40 /> hydra-genetics

[![Documentation](https://img.shields.io/badge/docs-latest-blue?logo=readthedocs&logoColor=white)](https://hydra-genetics.readthedocs.io/en/latest/)
[![Lint and Test](https://github.com/hydra-genetics/hydra-genetics/actions/workflows/main.yaml/badge.svg?branch=develop)](https://github.com/hydra-genetics/hydra-genetics/actions/workflows/main.yaml)
[![build mkdocs](https://github.com/hydra-genetics/hydra-genetics/actions/workflows/test-build-mkdocs.yaml/badge.svg)](https://github.com/hydra-genetics/hydra-genetics/actions/workflows/test-build-mkdocs.yaml)
![python](https://img.shields.io/badge/python-%3E%3D3.8%2C%3C3.12-blue)

A command-line tool that helps you create modules and pipelines, or add rules to an existing project. It can also generate the `samples.tsv` and `units.tsv` input files from FASTQ or BAM files with the `create-input-files` command. Their expected format is defined by the [units](https://github.com/hydra-genetics/hydra-genetics/blob/develop/hydra_genetics/pipeline-template/workflow/schemas/units.schema.yaml) and [samples](https://github.com/hydra-genetics/hydra-genetics/blob/develop/hydra_genetics/pipeline-template/workflow/schemas/samples.schema.yaml) schemas.

## Installation

hydra-genetics 4.x requires Python 3.8 to 3.11, as the pipelines it creates run on Snakemake 7.

```bash
# using venv and pip
python3.11 -m venv venv
source venv/bin/activate
pip install hydra-genetics

# using pixi
pixi init
pixi add "python>=3.8,<3.12"
pixi add --pypi hydra-genetics
```

See the [installation docs](https://hydra-genetics.readthedocs.io/en/latest/installation/) if Snakemake 7 fails to install with pip.

## Examples

```bash
# Create a new module
hydra-genetics create-pipeline -n snv -d "Collection of callers" -a "Patrik S" -e "p.s@mail.se" -g patrik -o snv

# Create a new smk file named "samtools.smk" with rule "samtools_rule2"
hydra-genetics create-rule -c rule2 -t samtools -m snv -a test2 -e "test@test"
# Add a rule to the existing "samtools.smk" file, the rule name will be "samtools_rule3"
hydra-genetics create-rule -c rule3 -t samtools -m snv -a test2 -e "test@test"

# -t/--tool can be skipped for a single-command tool, e.g. a script
# this will create a smk file named "super_script.smk" with a rule "super_script"
hydra-genetics create-rule -c super_script -m snv -a test2 -e "test@test"

# Create input files
hydra-genetics create-input-files -d path/dir1 -d path/dir2 -p Illumina

# Create singularity cache
# all containers specified in config.yaml will be included
hydra-genetics prepare-environment create-singularity-files -o singularity_cache -c config.yaml

# Download reference files listed in a validation file, then check them against the pipeline config
hydra-genetics references download -v config/references/references.yaml -o design_and_ref_files
hydra-genetics references validate -c config.yaml -v config/references/references.yaml -p design_and_ref_files
```
