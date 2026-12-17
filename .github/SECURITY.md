# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 1.x | yes |
| older than 1.0 | no |

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private reporting instead: on this repository open the
**Security** tab, choose **Advisories**, then **Report a vulnerability**. Only
the maintainers can read the report.

Please include:

- the version (`quay-registry-sync --version`) and how it is deployed
  (OpenShift or podman host)
- what an attacker can do, and what access they need to do it
- steps to reproduce, with a redacted `config.json` if it matters

You can expect a first answer within seven days. Once a fix is ready it is
released as a new patch version and described in the changelog, with credit
to the reporter unless you ask otherwise.

## What matters most for this project

The job holds a read login for one registry and a write login for another, so
these are the areas where a report is most valuable:

- anything that sends a login or a registry token to a host other than the
  registry it belongs to
- anything that writes a login to a log, the report or a file that outlives
  the run
- anything that makes the job delete content, or replace a tag without
  `--overwrite-changed`
- anything that lets content on one registry make the job write outside the
  organisations it was given

## Verifying a release

Release images are signed with cosign (keyless, GitHub's identity) and carry
an SBOM and build provenance. See [docs/releasing.md](../docs/releasing.md) for
the verify commands.
