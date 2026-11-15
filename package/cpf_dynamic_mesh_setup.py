import os

from maya import cmds, mel


_DEFAULT_SCRIPT_PATH = r"E:\TEST\cpf_dynamic_mesh\package\cpf_dynamic_mesh_setup.py"
_SCRIPT_PATH = globals().get("__file__", _DEFAULT_SCRIPT_PATH)
PLUGIN_PATH = os.path.join(os.path.dirname(os.path.abspath(_SCRIPT_PATH)), "cpfDynamicMesh.mll")
if not os.path.exists(PLUGIN_PATH):
    PLUGIN_PATH = r"E:\TEST\cpf_dynamic_mesh\package\cpfDynamicMesh.mll"


def load_plugin(path=PLUGIN_PATH):
    if not cmds.pluginInfo("cpfDynamicMesh", query=True, loaded=True):
        try:
            cmds.loadPlugin(path, quiet=True)
        except RuntimeError:
            cmds.loadPlugin("cpfDynamicMesh.mll", quiet=True)

    try:
        mel.eval("makePaintable -attrType multiFloat -sm deformer cpfDynamicMeshDeformer weights;")
    except RuntimeError:
        pass


def _mesh_transform_from_dag(node):
    if not node:
        return None

    bare = node.split(".", 1)[0]
    if not cmds.objExists(bare):
        return None

    node_type = cmds.nodeType(bare)
    if node_type == "mesh":
        parents = cmds.listRelatives(bare, parent=True, fullPath=True) or []
        return parents[0] if parents else None

    shapes = cmds.listRelatives(bare, shapes=True, noIntermediate=True, fullPath=True) or []
    if any(cmds.nodeType(shape) == "mesh" for shape in shapes):
        return bare
    return None


def _selected_mesh_transform_and_vertices():
    selection = cmds.ls(selection=True, long=True) or []
    if not selection:
        raise RuntimeError("Select a polygon mesh or mesh components first.")

    mesh = None
    component_selection = []
    for item in selection:
        if "." in item:
            component_selection.append(item)
        candidate = _mesh_transform_from_dag(item)
        if candidate:
            mesh = candidate
            break

    if not mesh:
        objects = cmds.ls(selection=True, long=True, objectsOnly=True) or []
        for obj in objects:
            candidate = _mesh_transform_from_dag(obj)
            if candidate:
                mesh = candidate
                break

    if not mesh:
        raise RuntimeError("Select a polygon mesh or mesh components first.")

    selected_vertices = []
    if component_selection:
        converted = cmds.polyListComponentConversion(component_selection, toVertex=True) or []
        selected_vertices = cmds.ls(converted, flatten=True, long=True) or []

    return mesh, selected_vertices


def _vertex_indices(vertices):
    indices = []
    for vertex in vertices:
        try:
            index_part = vertex.rsplit("[", 1)[1].rstrip("]")
            indices.append(int(index_part))
        except (IndexError, ValueError):
            pass
    return sorted(set(indices))


def _apply_component_weights(deformer, mesh, selected_vertices):
    if not selected_vertices:
        return

    shapes = cmds.listRelatives(mesh, shapes=True, noIntermediate=True, fullPath=True) or []
    if not shapes:
        return

    vertex_count = cmds.polyEvaluate(mesh, vertex=True)
    selected = set(_vertex_indices(selected_vertices))
    if not selected:
        return

    # Weight 1 is dynamic, weight 0 is pinned. Component selection means
    # "make these points dynamic and use the rest as anchors".
    for index in range(vertex_count):
        value = 1.0 if index in selected else 0.0
        cmds.setAttr("{}.weightList[0].weights[{}]".format(deformer, index), value)


def _bbox_center_and_radius(mesh, selected_vertices):
    targets = selected_vertices if selected_vertices else [mesh]
    bbox = cmds.exactWorldBoundingBox(targets)
    center = (
        (bbox[0] + bbox[3]) * 0.5,
        (bbox[1] + bbox[4]) * 0.5,
        (bbox[2] + bbox[5]) * 0.5,
    )
    extents = (bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2])
    target_max = max(extents)

    mesh_bbox = cmds.exactWorldBoundingBox(mesh)
    mesh_extents = (
        mesh_bbox[3] - mesh_bbox[0],
        mesh_bbox[4] - mesh_bbox[1],
        mesh_bbox[5] - mesh_bbox[2],
    )
    mesh_max = max(mesh_extents)
    fallback = max(mesh_max * 0.12, 0.1)

    if selected_vertices:
        radius = max(target_max * 0.75, fallback)
    else:
        radius = max(mesh_max * 0.42, fallback)
    return center, radius


def _create_sphere_collider(deformer, mesh, selected_vertices):
    center, radius = _bbox_center_and_radius(mesh, selected_vertices)
    collider = cmds.polySphere(
        name="cpfDyn_sphereCollider#",
        radius=1.0,
        subdivisionsX=16,
        subdivisionsY=8,
    )[0]
    cmds.setAttr("{}.translate".format(collider), *center)
    cmds.setAttr("{}.scale".format(collider), radius, radius, radius)
    cmds.connectAttr(
        "{}.worldMatrix[0]".format(collider),
        "{}.sphereCollider[0].sphereColMatrix".format(deformer),
        force=True,
    )
    cmds.setAttr("{}.sphereCollider[0].sphereColRadius".format(deformer), 1.0)
    cmds.setAttr("{}.collisionRadius".format(deformer), max(radius * 0.04, 0.001))
    return collider


def _timeline_min():
    try:
        return float(cmds.playbackOptions(query=True, minTime=True))
    except Exception:
        return 1.0


def create_dynamic_mesh(add_collider=True):
    load_plugin()

    mesh, selected_vertices = _selected_mesh_transform_and_vertices()
    vertex_count = cmds.polyEvaluate(mesh, vertex=True)
    cmds.select(mesh, replace=True)
    deformer = cmds.deformer(mesh, type="cpfDynamicMeshDeformer", name="cpfDynamicMeshDeformer#")[0]
    cmds.connectAttr("time1.outTime", "{}.time".format(deformer), force=True)

    cmds.setAttr("{}.resetTime".format(deformer), _timeline_min())
    cmds.setAttr("{}.gravity".format(deformer), 98.0)
    cmds.setAttr("{}.minStraight".format(deformer), 0.35)
    cmds.setAttr("{}.iterations".format(deformer), 100)
    cmds.setAttr("{}.substeps".format(deformer), 1)
    cmds.setAttr("{}.groundHeight".format(deformer), -10.0)
    if selected_vertices:
        selected = set(_vertex_indices(selected_vertices))
        for index in range(vertex_count):
            value = 1.0 if index in selected else 0.0
            cmds.setAttr("{}.weightList[0].weights[{}]".format(deformer, index), value)

    collider = None
    if add_collider:
        collider = _create_sphere_collider(deformer, mesh, selected_vertices)

    cmds.dgdirty(deformer)
    cmds.refresh(force=True)
    cmds.select(collider or mesh, replace=True)
    print("Created {} on {}".format(deformer, mesh))
    if collider:
        print("Move or scale {} to trigger realtime interaction.".format(collider))
    return deformer, collider


def reset_dynamic_mesh(deformer=None):
    if deformer is None:
        selection = cmds.ls(selection=True) or []
        deformer = next((node for node in selection if cmds.nodeType(node) == "cpfDynamicMeshDeformer"), None)
    if deformer is None:
        raise RuntimeError("Select a cpfDynamicMeshDeformer node or pass its name.")
    cmds.setAttr("{}.resetTime".format(deformer), cmds.currentTime(query=True))
    cmds.dgdirty(deformer)
    cmds.refresh(force=True)
