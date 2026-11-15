# Cloak Sim V2

Cloak Sim V2 is a Maya 2026 realtime mesh and curve dynamics tool. It runs
inside Maya and uses a bundled C++ deformer plug-in for viewport evaluation.

## Install Layout

Put these in Maya's scripts folder:

```text
Documents/maya/2026/scripts/CloakSimV2/
Documents/maya/2026/scripts/cloak_sim_v2.py
```

The `CloakSimV2` folder contains:

- `__init__.py`: import launcher, so Maya can run `import CloakSimV2`.
- `CLOAK_SIM_V2_LAUNCH_IN_MAYA.py`: launcher for Maya Script Editor.
- `cloak_sim_v2_ui.py`: Cloak Sim V2 UI and Maya-side workflow.
- `cloakSimV2Dynamic.mll`: internal C++ Maya plug-in used by Cloak Sim V2.
- `icons/`: flat UI icons.

## Run

In Maya 2026, open Script Editor > Python and run:

```python
import CloakSimV2
CloakSimV2.run()
```

Restart Maya before switching from older Cloak Sim V2 builds. Maya cannot unload
and replace a C++ plug-in cleanly after it has already created node types.

## Workflow

- Select mesh vertices, edges, faces, or curve CVs, then press `Run Physic`.
- Select a `CloakSimV2_in_*` input object, then press `Run Physic` to reselect its stored points.
- Edit physics attributes directly on the selected input object.
- `Pin Joint` adds selected joints or creates joint pins.
- `Passive Sphere` creates passive spheres. Right-click it for passive cylinders and passive linking.
- `Wind Light` creates wind controllers. Right-click it to link selected winds to selected inputs.
- `Mesh Follower` creates a vertex-follow group with a keyable locator inside, then parent-constrains the driven control or joint to that locator. It uses the Cloak Sim follower node directly, without follicle/hair nodes.

## Final Build

This build loads `cloakSimV2Dynamic.mll`.

For curve physics, joint pins still pull the curve through length constraints,
but pinned points no longer count as fixed rest-pose anchors for boundary hold.
Only truly non-physics points, such as an unselected endpoint, create that rest
anchor behavior.

## Notes

- Curve inputs use a wire profile by default: Min Straight 10, Solve % 20, Time Steps 1.
- With `Pin Smooth = 0`, only the pinned CV receives direct pin blending; connected CVs can still move through rope length constraints.
- `Envelope`, `Reset Time`, `Collision Radius`, and `Ground Height` are non-keyable Channel Box attributes.
- `Gravity` accepts negative values.
- `Solve %` has a minimum of `1`.
- Edge lengths are locked internally against the initial rest length.
- Passive sphere scale convention: `Scale X` is the radius, and `Scale Y/Z` follow `Scale X`.
- Passive cylinder scale convention: `Scale X` is radius, `Scale Z` follows `Scale X`, and `Scale Y` is height.
- Passive `Friction` defaults to `0`; `1` strongly sticks touching points to the collider surface.
