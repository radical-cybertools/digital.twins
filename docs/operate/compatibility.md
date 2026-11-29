# Compatibility

These are the versions the project last tested together.  The table is
generated from `deploy/install.sh`, so it always shows what the
installer pins.  `devel` can move ahead of these pins until they are
updated.

<!-- stack-table -->

Every host of a deployment needs the same set; see
[Status and limits › Versions](../overview/status-and-limits.md#versions)
for what the service checks.  To install these pins with the renamed
package, use the commands on
[Install](../tutorial/install.md#until-the-stack-is-released).

An endpoint that runs Dragon also needs rhapsody's `dragon` extra, which
the installer does not add.  At the pinned rhapsody commit the extra
requires `dragonhpc==0.14.0`.  See [HPC: Perlmutter](hpc-perlmutter.md).

The first PyPI releases replace this page: once the stack installs from
PyPI, the package's own dependency ranges state what is compatible.
