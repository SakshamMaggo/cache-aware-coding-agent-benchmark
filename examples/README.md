# Evidence and legacy samples

The files named `sample_*` come from the prototype through commit
`1a74354`. Keep them for historical inspection only. In particular, the
model fixer rebuilt its own message under every layout. The 11/12 counts
in `sample_model_experiment_results.csv` cannot answer any comparison of
layouts, cache performance or repair quality. The old prefix fields used
characters. The live dashboard and reports exclude these files.

The [controlled CPU study](../docs/current_results.md) describes the new
artifacts, assumptions, model revisions and commands.

`study/` contains the prior v2 prefill and simulation data. The independent
`paired/smol/` and `paired/coder/` directories contain the new CPU pilot.
Each has complete raw responses and a grade file linked to that run.
Treat responses as untrusted code and use the [Docker instructions](../docs/mac_integration.md)
for re-execution. The dashboard reads local pipeline files only.
