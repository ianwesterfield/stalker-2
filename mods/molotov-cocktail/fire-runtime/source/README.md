# Zone Kit asset snapshots

The pipelines build plugin assets in the local Zone Kit installation, then mirror the resulting source
assets here before cooking. Generated `.uasset` files use Git LFS. The game itself loads the cooked
pak/ucas/utoc output, not raw `.uasset` files; the pipelines deploy those cooked containers.

The local snapshots retain vanilla-asset overrides so the plugin can be opened in Zone Kit, but Git
ignores the `_STALKER2` override directory and the rag-fire and older rag-flame assets duplicated
from installed game content. The two rag-fire assets can be recreated locally with
`fire-runtime/scripts/pipeline.ps1 -Setup`. `T_FlameNoise`
and `T_RagCloth` remain local but are excluded from Git until their provenance is confirmed. The sync
script omits Niagara Baker-only assets. The generated, text-based
`graphs/BP_MolotovFire_EventGraph.t3d` is also kept here beside its readable Python generator in
`../editor/build_graph.py`.

To inspect the snapshots, copy the plugin folders into your local Zone Kit `Stalker2/Mods` directory.
Recreate ignored game-derived assets with the relevant pipelines before opening the Blueprints; the
MolotovFire Event Graph still needs the pipeline's documented paste-and-compile step in Zone Kit.
To rebuild the held-fire sampler, run `bottle-assets/pipeline.ps1 -SkipPreviews -SkipEditor -SkipCook -SkipDeploy`
to export the tail-only FBX, then `fire-runtime/scripts/pipeline.ps1 -Setup` to import it into MolotovFire and
generate the graph. The sampler follows the held bottle's rag pose and stays visible to mesh sampling,
but a zero-opacity masked material hides all its cloth; embers are enabled, while smoke and the
`fire001` flame sprites stay off.

The bottle keeps opaque `M_MolotovRag` on slot 2. Its narrow flame fringe uses unlit, masked
`M_MolotovRagFringe` on slot 3, with material droop disabled so only the rag bones move it. The two
materials share the animated atlas without stretching the cloth's flame mapping. Vertex alpha fades
the fringe's top and side boundaries. Tune its reach in `bottle-assets/flame_atlas_layout.py`, then run
the full bottle pipeline (with Blender); no MolotovFire graph paste is needed.
