import json
import inspect
import math
import os
import re

import maya.cmds as cmds
import maya.mel as mel
import maya.api.OpenMaya as om


CPF_TOOL_NAME = "Cloak Sim V2"
CPF_VER = "Realtime"
CPF_TAG = "CloakSimV2"
CPF_WIN = CPF_TAG + "_UI"
CPF_PIN_GRP = CPF_TAG + "_pins"
CPF_FOLLOW_GRP = CPF_TAG + "_followers"
CPF_FOLLOW_RADIUS_DEFAULT = 10.0
CPF_ADD_LAYER = CPF_TAG + "_ADD"
CPF_INPUT_PREFIX = CPF_TAG + "_in"
CPF_DATA = {"groups": {}, "ui": {}, "deformers": []}
CPF_DELETE_JOBS = {}
CPF_PASSIVE_DELETE_JOBS = {}
CPF_WIND_DELETE_JOBS = {}
CPF_FOLLOW_DELETE_JOBS = {}
CPF_FOLLOW_ATTR_JOBS = {}
CPF_FOLLOW_MESH_CALLBACKS = {}
CPF_FOLLOW_UPDATE_JOB = None
CPF_FOLLOW_UPDATE_SCHEDULED = False
CPF_PIN_DELETE_JOBS = {}
CPF_PIN_JOINT_DELETE_JOBS = {}
CPF_WEIGHT_JOBS = {}
CPF_WEIGHT_CALLBACKS = {}
CPF_WEIGHT_UPDATE_PENDING = set()
CPF_WEIGHT_UPDATE_SCHEDULED = False
CPF_CLEANUP_JOB = None

CPF_INPUT_ATTRS = (
    "envelope", "resetTime", "gravity", "damping",
    "minStraight", "iterations", "substeps", "collisionRadius", "groundHeight",
)
CPF_PROFILE_DEFAULTS = {
    "surface": {"damping": 0.92, "minStraight": 0.5, "iterations": 100, "substeps": 1},
    "wire": {"damping": 0.94, "minStraight": 10.0, "iterations": 20, "substeps": 1},
}

PLUGIN_NAME = "cloakSimV2Dynamic"
OLD_ANCHORFIX_PLUGIN_NAME = "cloakSimV2Dynamic_anchorfix"
OLD_CONTACT_PLUGIN_NAME = "cloakSimV2Dynamic_contact"
OLD_PINFIX_PLUGIN_NAME = "cloakSimV2Dynamic_pinfix"
OLD_ROPE_PLUGIN_NAME = "cloakSimV2Dynamic_rope"
OLD_PLUGIN_NAME = "cpfDynamicMesh"
OLD_RT_PLUGIN_NAME = "cpfDynamicMesh_rt"
OLD_ADAPTIVE_PLUGIN_NAME = "cpfDynamicMesh_rt_adaptive"
OLD_SLIM_PLUGIN_NAME = "cpfDynamicMesh_rt_slim"
OLD_APPLY_PLUGIN_NAME = "cpfDynamicMesh_rt_apply"
OLD_MANAGE_PLUGIN_NAME = "cpfDynamicMesh_rt_manage"
OLD_TENSION_PLUGIN_NAME = "cpfDynamicMesh_rt_tension"
OLD_GEO_PLUGIN_NAME = "cpfDynamicMesh_rt_geo"
OLD_BRUSH_PLUGIN_NAME = "cpfDynamicMesh_rt_brush"
OLD_LOCK_PLUGIN_NAME = "cpfDynamicMesh_rt_lock"
OLD_NOSTRETCH_PLUGIN_NAME = "cpfDynamicMesh_rt_nostretch"
OLD_NOMOTION_PLUGIN_NAME = "cpfDynamicMesh_rt_nomotion"
OLD_CLEAN_PLUGIN_NAME = "cpfDynamicMesh_rt_clean"
OLD_NOSURFACE_PLUGIN_NAME = "cpfDynamicMesh_rt_nosurface"
OLD_PERCENT_PLUGIN_NAME = "cpfDynamicMesh_rt_percent"


def CPF_script_dir():
    script_path = globals().get("__file__")
    if not script_path:
        frame_path = inspect.currentframe().f_code.co_filename
        if frame_path and not frame_path.startswith("<"):
            script_path = frame_path
    candidates = []
    if script_path:
        candidates.append(os.path.dirname(os.path.abspath(script_path)))
    env_dir = os.environ.get("CLOAK_SIM_DIR") or os.environ.get("CPD_REALTIME_MESH_DIR")
    if env_dir:
        candidates.append(os.path.abspath(env_dir))
    candidates.append(os.getcwd())
    candidates.append(r"E:\TEST\cpf_dynamic_mesh\package")
    plugin_files = ("cloakSimV2Dynamic.mll", "cloakSimV2Dynamic_anchorfix.mll", "cloakSimV2Dynamic_rope.mll", "cloakSimV2Dynamic_pinfix.mll", "cloakSimV2Dynamic_contact.mll", "cpfDynamicMesh_mv_follow.mll", "cpfDynamicMesh_rt_adaptive.mll")
    for folder in candidates:
        if folder and any(os.path.exists(os.path.join(folder, filename)) for filename in plugin_files):
            return folder
    return candidates[0]


PLUGIN_PATH = os.path.join(CPF_script_dir(), "cloakSimV2Dynamic.mll")


def CPF_icon(*names):
    maya_root = os.environ.get("MAYA_LOCATION") or r"C:\Program Files\Autodesk\Maya2026"
    roots = [
        os.path.join(CPF_script_dir(), "icons"),
        os.path.join(maya_root, "icons"),
        os.path.join(maya_root, "plug-ins", "xgen", "icons"),
        os.path.join(maya_root, "plug-ins", "MASH", "icons"),
        os.path.join(maya_root, "plug-ins", "sweep", "icons"),
    ]
    for name in names:
        if not name:
            continue
        if os.path.isabs(name) and os.path.exists(name):
            return name.replace("\\", "/")
        for root in roots:
            path = os.path.join(root, name)
            if os.path.exists(path):
                return path.replace("\\", "/")
    return names[0] if names else ""


def CPF_icon_button(label, icon, command, height=32, width=None, annotation=None):
    kwargs = {
        "style": "iconAndTextHorizontal",
        "image1": CPF_icon(icon),
        "label": label,
        "h": height,
        "c": command,
        "ann": annotation or label,
    }
    if width is not None:
        kwargs["w"] = width
    return cmds.iconTextButton(**kwargs)


def CPF_icon_menu_item(parent, label, icon, command):
    return cmds.menuItem(parent=parent, l=label, image=CPF_icon(icon), c=command)


def CPF_add_plugin_path(folder):
    folder = os.path.normpath(os.path.abspath(folder))
    current = os.environ.get("MAYA_PLUG_IN_PATH", "")
    paths = [os.path.normpath(os.path.abspath(p)) for p in current.split(os.pathsep) if p]
    if folder not in paths:
        os.environ["MAYA_PLUG_IN_PATH"] = folder + (os.pathsep + current if current else "")


def CPF_load_plugin():
    if cmds.pluginInfo(PLUGIN_NAME, q=True, loaded=True):
        pass
    elif cmds.pluginInfo(OLD_ANCHORFIX_PLUGIN_NAME, q=True, loaded=True):
        raise RuntimeError("An older Cloak Sim V2 anchor-fix plugin is already loaded. Restart Maya, then run this final build again.")
    elif cmds.pluginInfo(OLD_CONTACT_PLUGIN_NAME, q=True, loaded=True):
        raise RuntimeError("An older Cloak Sim V2 contact plugin is already loaded. Restart Maya, then run this final build again.")
    elif cmds.pluginInfo(OLD_PINFIX_PLUGIN_NAME, q=True, loaded=True):
        raise RuntimeError("An older Cloak Sim V2 pin-fix plugin is already loaded. Restart Maya, then run this final build again.")
    elif cmds.pluginInfo(OLD_ROPE_PLUGIN_NAME, q=True, loaded=True):
        raise RuntimeError("An older Cloak Sim V2 rope plugin is already loaded. Restart Maya, then run this final build again.")
    elif (
        cmds.pluginInfo(OLD_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_RT_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_ADAPTIVE_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_SLIM_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_APPLY_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_MANAGE_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_TENSION_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_GEO_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_BRUSH_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_LOCK_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_NOSTRETCH_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_NOMOTION_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_CLEAN_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_NOSURFACE_PLUGIN_NAME, q=True, loaded=True)
        or cmds.pluginInfo(OLD_PERCENT_PLUGIN_NAME, q=True, loaded=True)
    ):
        raise RuntimeError("An older Cloak Sim physics plugin is already loaded. Restart Maya, then run the launcher again.")
    else:
        plugin_path = os.path.normpath(os.path.abspath(PLUGIN_PATH))
        plugin_dir = os.path.dirname(plugin_path)
        CPF_add_plugin_path(plugin_dir)
        if not os.path.exists(plugin_path):
            raise RuntimeError("cpfDynamicMesh plug-in file was not found: %s" % plugin_path)
        try:
            cmds.loadPlugin(plugin_path, quiet=True)
        except RuntimeError as exc:
            raise RuntimeError("Could not load cpfDynamicMesh plug-in at %s. Maya said: %s" % (plugin_path, exc))
    try:
        mel.eval("makePaintable -attrType multiFloat -sm deformer cloakSimV2Deformer weights;")
    except RuntimeError:
        pass


def CPF_short(n):
    return n.split("|")[-1].split(":")[-1]


def CPF_long(n):
    if not n:
        return n
    return (cmds.ls(n, l=True) or [n])[0]


def CPF_world_matrix(node):
    try:
        return cmds.xform(node, q=True, ws=True, m=True)
    except Exception:
        return [
            1.0, 0.0, 0.0, 0.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0,
            0.0, 0.0, 0.0, 1.0,
        ]


def CPF_set_matrix_attr(node, attr, matrix):
    if not cmds.objExists(node + "." + attr):
        cmds.addAttr(node, ln=attr, dt="matrix")
    cmds.setAttr(node + "." + attr, matrix, type="matrix")


def CPF_nshort(n, limit=10):
    s = re.sub(r"[^A-Za-z0-9_]+", "_", CPF_short(n))
    return s[-limit:] if len(s) > limit else s


def CPF_selected_transforms():
    out = []
    for o in cmds.ls(sl=True, l=True) or []:
        node = o.split(".", 1)[0]
        if not cmds.objExists(node):
            continue
        if cmds.nodeType(node) == "transform":
            out.append(node)
        else:
            parents = cmds.listRelatives(node, p=True, f=True) or []
            out.extend(parents)
    return list(dict.fromkeys(out))


def CPF_mesh_transform_from_item(item):
    node = item.split(".", 1)[0]
    if not cmds.objExists(node):
        return None
    if cmds.nodeType(node) == "mesh":
        parents = cmds.listRelatives(node, p=True, f=True) or []
        return parents[0] if parents else None
    shapes = cmds.listRelatives(node, s=True, ni=True, f=True) or []
    if any(cmds.nodeType(s) == "mesh" for s in shapes):
        return node
    return None


def CPF_mesh_shape(mesh):
    if mesh and cmds.objExists(mesh) and cmds.nodeType(mesh) == "mesh":
        return mesh
    shapes = cmds.listRelatives(mesh, s=True, ni=True, f=True) or []
    for shape in shapes:
        if cmds.nodeType(shape) == "mesh":
            return shape
    return None


def CPF_curve_transform_from_item(item):
    node = item.split(".", 1)[0]
    if not cmds.objExists(node):
        return None
    if cmds.nodeType(node) == "nurbsCurve":
        parents = cmds.listRelatives(node, p=True, f=True) or []
        return parents[0] if parents else None
    shapes = cmds.listRelatives(node, s=True, ni=True, f=True) or []
    if any(cmds.nodeType(s) == "nurbsCurve" for s in shapes):
        return node
    return None


def CPF_curve_shape(curve):
    if curve and cmds.objExists(curve) and cmds.nodeType(curve) == "nurbsCurve":
        return curve
    shapes = cmds.listRelatives(curve, s=True, ni=True, f=True) or []
    for shape in shapes:
        if cmds.nodeType(shape) == "nurbsCurve":
            return shape
    return None


def CPF_geometry_transform_from_item(item):
    return CPF_mesh_transform_from_item(item) or CPF_curve_transform_from_item(item)


def CPF_geometry_shape(geo, mode=None):
    mode = mode or CPF_geometry_mode(geo)
    if mode == "Curve":
        return CPF_curve_shape(geo)
    return CPF_mesh_shape(geo)


def CPF_geometry_mode(geo):
    if geo and CPF_curve_shape(geo):
        return "Curve"
    return "Mesh"


def CPF_vertex_indices_from_selection(selection):
    converted = cmds.polyListComponentConversion(selection, tv=True) or []
    verts = cmds.ls(converted, fl=True, l=True) or []
    out = []
    for v in verts:
        try:
            out.append(int(v.rsplit("[", 1)[1].rstrip("]")))
        except Exception:
            pass
    return sorted(set(out)), verts


def CPF_cv_indices_from_selection(selection):
    cvs = [c for c in cmds.ls(selection, fl=True, l=True) or [] if ".cv[" in c]
    out = []
    for cv in cvs:
        try:
            out.append(int(cv.rsplit("[", 1)[1].rstrip("]")))
        except Exception:
            pass
    return sorted(set(out)), cvs


def CPF_mesh_fn(mesh):
    shape = CPF_mesh_shape(mesh)
    if not shape:
        return None
    try:
        sel = om.MSelectionList()
        sel.add(shape)
        return om.MFnMesh(sel.getDagPath(0))
    except Exception:
        return None


def CPF_profile_defaults(profile):
    return CPF_PROFILE_DEFAULTS.get(profile, CPF_PROFILE_DEFAULTS["surface"])


def CPF_selection_profile(mesh, ids, selection=None):
    selection = selection or []
    if not ids:
        return "surface"

    mesh_prefixes = set()
    for item in selection:
        candidate = CPF_mesh_transform_from_item(item)
        if candidate == mesh:
            mesh_prefixes.add(item)

    has_face_components = any(".f[" in item for item in mesh_prefixes)
    has_edge_components = any(".e[" in item for item in mesh_prefixes)

    if has_face_components:
        return "surface"
    if has_edge_components:
        return "wire"
    if not any("." in item for item in mesh_prefixes):
        return "surface"

    selected = set(int(i) for i in ids)
    fn = CPF_mesh_fn(mesh)
    if not fn:
        return "surface"

    try:
        for face_index in range(fn.numPolygons):
            verts = fn.getPolygonVertices(face_index)
            if sum(1 for v in verts if int(v) in selected) >= 3:
                return "surface"
    except Exception:
        return "surface"

    return "wire"


def CPF_mesh_vtx_count(mesh):
    try:
        return int(cmds.polyEvaluate(mesh, v=True))
    except Exception:
        return 0


def CPF_curve_cv_count(curve):
    try:
        return len(cmds.ls(curve + ".cv[*]", fl=True) or [])
    except Exception:
        return 0


def CPF_geometry_point_count(geo, mode=None):
    mode = mode or CPF_geometry_mode(geo)
    if mode == "Curve":
        return CPF_curve_cv_count(geo)
    return CPF_mesh_vtx_count(geo)


def CPF_comp(geo, i, mode="Mesh"):
    if mode == "Curve":
        return "%s.cv[%d]" % (geo, int(i))
    return "%s.vtx[%d]" % (geo, int(i))


def CPF_attr_exists(node, attr):
    return cmds.objExists(node + "." + attr)


def CPF_input_name(mesh):
    return "%s_%s#" % (CPF_INPUT_PREFIX, CPF_nshort(mesh, 8))


def CPF_is_input(obj):
    try:
        return bool(CPF_attr_exists(obj, "cpfPhysicsInput") and cmds.getAttr(obj + ".cpfPhysicsInput"))
    except Exception:
        return False


def CPF_selected_input_nodes():
    out = []
    for item in cmds.ls(sl=True, l=True) or []:
        node = item.split(".", 1)[0]
        if cmds.objExists(node) and CPF_is_input(node):
            out.append(node)
    return list(dict.fromkeys(out))


def CPF_all_input_nodes():
    return [n for n in cmds.ls(type="transform", l=True) or [] if CPF_is_input(n)]


def CPF_input_deformer(input_node):
    if not input_node or not cmds.objExists(input_node):
        return None
    try:
        node = cmds.getAttr(input_node + ".cpfDeformer") if CPF_attr_exists(input_node, "cpfDeformer") else None
    except Exception:
        node = None
    if node and cmds.objExists(node):
        return node
    try:
        con = cmds.listConnections(input_node + ".cpfDeformerMessage", s=False, d=True) or []
        for item in con:
            if cmds.objExists(item) and cmds.nodeType(item) == "cloakSimV2Deformer":
                return item
    except Exception:
        pass
    return None


def CPF_forget_deformer(node):
    CPF_DATA["deformers"] = [n for n in CPF_DATA.get("deformers", []) if n != node and cmds.objExists(n)]


def CPF_delete_deformer_for_input(deformer):
    mesh = None
    try:
        mesh = CPF_deformer_mesh(deformer) if deformer and cmds.objExists(deformer) else None
    except Exception:
        mesh = None
    try:
        if deformer and cmds.objExists(deformer):
            cmds.delete(deformer)
    except Exception:
        pass
    CPF_forget_deformer(deformer)
    try:
        CPF_update()
    except Exception:
        pass
    try:
        if mesh and cmds.objExists(mesh):
            cmds.dgdirty(mesh)
            cmds.refresh(f=True)
    except Exception:
        pass


def CPF_tag_deformer_input(deformer, ctrl):
    if not deformer or not ctrl:
        return
    try:
        if not CPF_attr_exists(deformer, "cpfInputController"):
            cmds.addAttr(deformer, ln="cpfInputController", dt="string")
        cmds.setAttr(deformer + ".cpfInputController", ctrl, type="string")
    except Exception:
        pass
    try:
        if not CPF_attr_exists(deformer, "cpfInputControllerMessage"):
            cmds.addAttr(deformer, ln="cpfInputControllerMessage", at="message")
        if not cmds.isConnected(ctrl + ".message", deformer + ".cpfInputControllerMessage"):
            cmds.connectAttr(ctrl + ".message", deformer + ".cpfInputControllerMessage", f=True)
    except Exception:
        pass


def CPF_install_input_delete_job(input_node, deformer):
    if not input_node or not deformer or not cmds.objExists(input_node):
        return
    if CPF_DELETE_JOBS.get(input_node):
        return

    def _delete_linked_deformer():
        CPF_delete_deformer_for_input(deformer)

    try:
        CPF_DELETE_JOBS[input_node] = cmds.scriptJob(
            nodeDeleted=[input_node, _delete_linked_deformer],
            killWithScene=True,
            compressUndo=True,
        )
    except Exception:
        pass


def CPF_install_existing_delete_jobs():
    for ctrl in CPF_all_input_nodes():
        node = CPF_input_deformer(ctrl)
        if node:
            CPF_install_input_delete_job(ctrl, node)
        CPF_fix_input_attr_limits(ctrl)


def CPF_fix_input_attr_limits(ctrl):
    if not ctrl or not cmds.objExists(ctrl):
        return
    if CPF_attr_exists(ctrl, "envelope"):
        try:
            cmds.addAttr(ctrl, e=True, ln="envelope", minValue=0.0, maxValue=1.0)
        except Exception:
            pass
    for attr in ("envelope", "resetTime", "collisionRadius", "groundHeight"):
        CPF_make_attr_nonkeyable(ctrl, attr)
    if CPF_attr_exists(ctrl, "gravity"):
        try:
            cmds.addAttr(ctrl, e=True, ln="gravity", hasMinValue=False)
        except Exception:
            pass
    if CPF_attr_exists(ctrl, "iterations"):
        try:
            cmds.addAttr(ctrl, e=True, ln="iterations", minValue=1, maxValue=100)
        except Exception:
            pass
        try:
            if int(cmds.getAttr(ctrl + ".iterations")) < 1:
                cmds.setAttr(ctrl + ".iterations", 1)
        except Exception:
            pass
    for attr in ("spring", "stretch", "stretchPercent", "motionFollow", "motionSamples", "followPose", "surfaceTension"):
        if CPF_attr_exists(ctrl, attr):
            try:
                for dst in cmds.listConnections(ctrl + "." + attr, s=False, d=True, p=True) or []:
                    try:
                        cmds.disconnectAttr(ctrl + "." + attr, dst)
                    except Exception:
                        pass
                cmds.deleteAttr(ctrl + "." + attr)
            except Exception:
                pass
        try:
            value = float(cmds.getAttr(ctrl + ".envelope"))
            if value < 0.0 or value > 1.0:
                cmds.setAttr(ctrl + ".envelope", max(0.0, min(value, 1.0)))
        except Exception:
            pass


def CPF_cleanup_orphan_deformers(*a):
    for node in cmds.ls(type="cloakSimV2Deformer") or []:
        if not (CPF_attr_exists(node, "cpfInputController") or CPF_attr_exists(node, "cpfInputControllerMessage")):
            continue
        ctrl_exists = False
        try:
            con = cmds.listConnections(node + ".cpfInputControllerMessage", s=True, d=False) or []
            ctrl_exists = any(cmds.objExists(c) for c in con)
        except Exception:
            pass
        if not ctrl_exists:
            try:
                ctrl = cmds.getAttr(node + ".cpfInputController") if CPF_attr_exists(node, "cpfInputController") else None
                ctrl_exists = bool(ctrl and cmds.objExists(ctrl))
            except Exception:
                ctrl_exists = False
        if not ctrl_exists:
            CPF_delete_deformer_for_input(node)


def CPF_cleanup_scene(*a):
    CPF_cleanup_orphan_deformers()
    CPF_cleanup_orphan_passive_slots()
    CPF_cleanup_orphan_wind_slots()
    CPF_cleanup_mesh_followers()
    CPF_cleanup_orphan_pin_targets()
    CPF_cleanup_weight_watchers()


def CPF_install_cleanup_job():
    global CPF_CLEANUP_JOB
    try:
        if CPF_CLEANUP_JOB and cmds.scriptJob(exists=CPF_CLEANUP_JOB):
            return
    except Exception:
        pass
    try:
        CPF_CLEANUP_JOB = cmds.scriptJob(
            event=["SelectionChanged", CPF_cleanup_scene],
            killWithScene=True,
            compressUndo=True,
        )
    except Exception:
        CPF_CLEANUP_JOB = None


def CPF_input_mesh(input_node):
    try:
        mesh = cmds.getAttr(input_node + ".cpfMesh")
    except Exception:
        mesh = None
    return mesh if mesh and cmds.objExists(mesh) else None


def CPF_input_shape(input_node):
    try:
        shape = cmds.getAttr(input_node + ".cpfShape")
    except Exception:
        shape = None
    return shape if shape and cmds.objExists(shape) else None


def CPF_input_ids(input_node):
    try:
        data = json.loads(cmds.getAttr(input_node + ".cpfPointIds") or "[]")
    except Exception:
        data = []
    return sorted(set(int(i) for i in data))


def CPF_input_profile(input_node):
    try:
        profile = cmds.getAttr(input_node + ".cpfProfile")
    except Exception:
        profile = None
    return profile if profile in CPF_PROFILE_DEFAULTS else "surface"


def CPF_input_mode(input_node):
    try:
        mode = cmds.getAttr(input_node + ".cpfGeometryType") if CPF_attr_exists(input_node, "cpfGeometryType") else None
    except Exception:
        mode = None
    if mode in ("Mesh", "Curve"):
        return mode
    geo = CPF_input_mesh(input_node)
    shape = CPF_input_shape(input_node)
    if shape and cmds.objExists(shape) and cmds.nodeType(shape) == "nurbsCurve":
        return "Curve"
    if geo and CPF_curve_shape(geo):
        return "Curve"
    return "Mesh"


def CPF_hide_transform_channels(node):
    for attr in (
        "tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz",
        "v", "shearXY", "shearXZ", "shearYZ", "rotateOrder",
        "rotateAxisX", "rotateAxisY", "rotateAxisZ",
        "inheritsTransform",
    ):
        if CPF_attr_exists(node, attr):
            try:
                cmds.setAttr(node + "." + attr, keyable=False, channelBox=False)
            except Exception:
                pass
            try:
                cmds.setAttr(node + "." + attr, lock=True)
            except Exception:
                pass


def CPF_make_attr_nonkeyable(node, attr, channel_box=True):
    if not CPF_attr_exists(node, attr):
        return
    try:
        cmds.setAttr(node + "." + attr, keyable=False, channelBox=bool(channel_box))
    except Exception:
        pass


def CPF_add_input_attr(node, attr, nice, kind="double", default=0.0, min_value=None, max_value=None):
    if CPF_attr_exists(node, attr):
        return
    kwargs = {"ln": attr, "nn": nice, "k": True}
    if kind == "bool":
        kwargs.update({"at": "bool", "dv": bool(default)})
    elif kind == "long":
        kwargs.update({"at": "long", "dv": int(default)})
    elif kind == "time":
        kwargs.update({"at": "time", "dv": float(default)})
    else:
        kwargs.update({"at": "double", "dv": float(default)})
    if min_value is not None:
        kwargs["minValue"] = min_value
    if max_value is not None:
        kwargs["maxValue"] = max_value
    cmds.addAttr(node, **kwargs)
    try:
        cmds.setAttr(node + "." + attr, default)
    except Exception:
        pass


def CPF_create_input_controller(mesh, shape, ids, deformer, profile="surface", mode="Mesh"):
    profile = profile if profile in CPF_PROFILE_DEFAULTS else "surface"
    profile_defaults = CPF_profile_defaults(profile)
    ctrl = cmds.createNode("transform", name=CPF_input_name(mesh), parent=mesh)
    CPF_hide_transform_channels(ctrl)

    cmds.addAttr(ctrl, ln="cpfPhysicsInput", at="bool")
    cmds.setAttr(ctrl + ".cpfPhysicsInput", 1)
    cmds.addAttr(ctrl, ln="cpfMesh", dt="string")
    cmds.addAttr(ctrl, ln="cpfShape", dt="string")
    cmds.addAttr(ctrl, ln="cpfDeformer", dt="string")
    cmds.addAttr(ctrl, ln="cpfPointIds", dt="string")
    cmds.addAttr(ctrl, ln="cpfProfile", dt="string")
    cmds.addAttr(ctrl, ln="cpfGeometryType", dt="string")
    cmds.addAttr(ctrl, ln="cpfDeformerMessage", at="message")
    cmds.setAttr(ctrl + ".cpfMesh", mesh, type="string")
    cmds.setAttr(ctrl + ".cpfShape", shape, type="string")
    cmds.setAttr(ctrl + ".cpfDeformer", deformer, type="string")
    cmds.setAttr(ctrl + ".cpfPointIds", json.dumps(sorted(int(i) for i in ids)), type="string")
    cmds.setAttr(ctrl + ".cpfProfile", profile, type="string")
    cmds.setAttr(ctrl + ".cpfGeometryType", mode, type="string")
    try:
        cmds.connectAttr(ctrl + ".cpfDeformerMessage", deformer + ".message", f=True)
    except Exception:
        pass
    CPF_tag_deformer_input(deformer, ctrl)

    CPF_add_input_attr(ctrl, "envelope", "Envelope", default=1.0, min_value=0.0, max_value=1.0)
    CPF_add_input_attr(ctrl, "resetTime", "Reset Time", kind="time", default=CPF_timeline_min())
    CPF_add_input_attr(ctrl, "gravity", "Gravity", default=98.0)
    CPF_add_input_attr(ctrl, "damping", "Damping", default=profile_defaults["damping"], min_value=0.0)
    CPF_add_input_attr(ctrl, "minStraight", "Min Straight", default=profile_defaults["minStraight"], min_value=0.0)
    CPF_add_input_attr(ctrl, "iterations", "Solve %", kind="long", default=profile_defaults["iterations"], min_value=1, max_value=100)
    CPF_add_input_attr(ctrl, "substeps", "Time Steps", kind="long", default=profile_defaults["substeps"], min_value=1)
    CPF_add_input_attr(ctrl, "collisionRadius", "Collision Radius", default=0.0, min_value=0.0)
    CPF_add_input_attr(ctrl, "groundHeight", "Ground Height", default=-10.0)
    for attr in ("envelope", "resetTime", "collisionRadius", "groundHeight"):
        CPF_make_attr_nonkeyable(ctrl, attr)

    for attr in CPF_INPUT_ATTRS:
        try:
            cmds.connectAttr(ctrl + "." + attr, deformer + "." + attr, f=True)
        except Exception:
            pass

    for attr in ("cpfPhysicsInput", "cpfMesh", "cpfShape", "cpfDeformer", "cpfPointIds", "cpfProfile", "cpfGeometryType", "cpfDeformerMessage"):
        try:
            cmds.setAttr(ctrl + "." + attr, keyable=False, channelBox=False)
        except Exception:
            pass
    CPF_install_input_delete_job(ctrl, deformer)
    return ctrl


def CPF_input_groups(inputs):
    groups = {}
    for ctrl in inputs:
        mesh = CPF_input_mesh(ctrl)
        mode = CPF_input_mode(ctrl)
        shape = CPF_input_shape(ctrl) or (CPF_geometry_shape(mesh, mode) if mesh else None)
        ids = CPF_input_ids(ctrl)
        if mesh and shape and ids:
            groups[shape] = {"tr": mesh, "mode": mode, "ids": ids, "input": ctrl, "profile": CPF_input_profile(ctrl)}
    return groups


def CPF_load_phys(*a):
    selection = cmds.ls(sl=True, l=True) or []
    if not selection:
        raise RuntimeError("Select mesh vertices/edges/faces, curve CVs, or a mesh/curve transform.")

    input_nodes = CPF_selected_input_nodes()
    if input_nodes:
        groups = CPF_input_groups(input_nodes)
        if not groups:
            raise RuntimeError("Selected input object has no stored vertices.")
        CPF_DATA["groups"] = groups
        CPF_update()
        CPF_select_loaded()
        return groups

    groups = {}
    by_mesh = {}
    by_curve = {}
    component_selection = [s for s in selection if "." in s]

    if component_selection:
        ids, verts = CPF_vertex_indices_from_selection(component_selection)
        for v in verts:
            mesh = CPF_mesh_transform_from_item(v)
            if mesh:
                by_mesh.setdefault(mesh, set()).add(int(v.rsplit("[", 1)[1].rstrip("]")))

        cv_ids, cvs = CPF_cv_indices_from_selection(component_selection)
        for cv in cvs:
            curve = CPF_curve_transform_from_item(cv)
            if curve:
                by_curve.setdefault(curve, set()).add(int(cv.rsplit("[", 1)[1].rstrip("]")))

        if not by_mesh and not by_curve:
            raise RuntimeError("No mesh vertices or curve CVs found in selection.")
    else:
        for item in selection:
            mesh = CPF_mesh_transform_from_item(item)
            if mesh:
                count = CPF_mesh_vtx_count(mesh)
                by_mesh.setdefault(mesh, set()).update(range(count))
                continue
            curve = CPF_curve_transform_from_item(item)
            if curve:
                count = CPF_curve_cv_count(curve)
                by_curve.setdefault(curve, set()).update(range(count))

    for mesh, ids in by_mesh.items():
        shape = CPF_mesh_shape(mesh)
        if not shape:
            continue
        groups[shape] = {
            "tr": mesh,
            "mode": "Mesh",
            "ids": sorted(ids),
            "profile": CPF_selection_profile(mesh, sorted(ids), selection),
            "initial": {},
        }

    for curve, ids in by_curve.items():
        shape = CPF_curve_shape(curve)
        if not shape:
            continue
        groups[shape] = {
            "tr": curve,
            "mode": "Curve",
            "ids": sorted(ids),
            "profile": "wire",
            "initial": {},
        }

    if not groups:
        raise RuntimeError("Cloak Sim V2 supports polygon mesh vertices and curve CVs.")

    CPF_DATA["groups"] = groups
    CPF_update()
    CPF_select_loaded()
    return groups


def CPF_select_loaded(*a):
    comps = []
    input_nodes = CPF_selected_input_nodes()
    if input_nodes:
        for ctrl in input_nodes:
            geo = CPF_input_mesh(ctrl)
            mode = CPF_input_mode(ctrl)
            comps.extend(CPF_comp(geo, i, mode) for i in CPF_input_ids(ctrl) if geo)
    else:
        nodes = CPF_selected_deformer_nodes(allow_multiple=True)
        if nodes:
            for node in nodes:
                geo = CPF_deformer_mesh(node)
                if geo:
                    mode = CPF_geometry_mode(geo)
                    comps.extend(CPF_comp(geo, i, mode) for i in CPF_dynamic_ids(node, geo))
        else:
            for d in CPF_DATA.get("groups", {}).values():
                geo = d.get("tr")
                mode = d.get("mode", CPF_geometry_mode(geo))
                comps.extend(CPF_comp(geo, i, mode) for i in d.get("ids", []))
    if comps:
        cmds.select(comps, r=True)


def CPF_loaded_count_mode():
    pts = 0
    modes = set()
    inputs = CPF_selected_input_nodes()
    if inputs:
        for ctrl in inputs:
            pts += len(CPF_input_ids(ctrl))
            modes.add(CPF_input_mode(ctrl))
        return pts, "Input"
    for d in CPF_DATA.get("groups", {}).values():
        pts += len(d.get("ids", []))
        modes.add(d.get("mode", "Mesh"))
    return pts, "None" if not modes else "+".join(sorted(modes))


def CPF_group_pins():
    if not cmds.objExists(CPF_PIN_GRP):
        cmds.group(em=True, n=CPF_PIN_GRP)
    return CPF_PIN_GRP


def CPF_ensure_pin_attrs(loc):
    if not cmds.objExists(loc + ".cpfPinStrength"):
        cmds.addAttr(loc, ln="cpfPinStrength", nn="Pin Strength", at="double", min=0, max=1, dv=1, k=True)
    if not cmds.objExists(loc + ".cpfPinSmooth"):
        cmds.addAttr(loc, ln="cpfPinSmooth", nn="Pin Smooth", at="double", min=0, dv=0, k=True)
    if not cmds.objExists(loc + ".cpfPinJoint"):
        cmds.addAttr(loc, ln="cpfPinJoint", dt="string")
    CPF_install_pin_delete_job(loc)


def CPF_find_pin(shape, index):
    for n in CPF_all_pin_nodes():
        try:
            if cmds.objExists(n + ".cpfCurvePin") and cmds.getAttr(n + ".cpfCurvePin"):
                if cmds.getAttr(n + ".cpfCurveShape") == shape and int(cmds.getAttr(n + ".cpfCvIndex")) == int(index):
                    return n
        except Exception:
            pass
    return None


def CPF_all_pin_nodes():
    out = []
    for node_type in ("transform", "joint"):
        for node in cmds.ls(type=node_type, l=True) or []:
            if CPF_is_pin_node(node):
                out.append(CPF_long(node))
    return list(dict.fromkeys(out))


def CPF_is_pin_node(node):
    try:
        return bool(cmds.objExists(node + ".cpfCurvePin") and cmds.getAttr(node + ".cpfCurvePin"))
    except Exception:
        return False


def CPF_selected_pin_nodes():
    out = []
    for node in cmds.ls(sl=True, l=True) or []:
        base = node.split(".", 1)[0]
        if cmds.objExists(base) and CPF_is_pin_node(base):
            out.append(CPF_long(base))
            continue
        if cmds.objExists(base) and cmds.nodeType(base) == "joint":
            pin = CPF_pin_for_joint(base)
            if pin:
                out.append(CPF_long(pin))
    return list(dict.fromkeys(out))


def CPF_pin_weight_joint(pin):
    if not pin or not cmds.objExists(pin):
        return None
    if cmds.nodeType(pin) == "joint":
        try:
            if cmds.objExists(pin + ".cpfPinWeightJoint") and cmds.getAttr(pin + ".cpfPinWeightJoint"):
                return CPF_long(pin)
        except Exception:
            pass
    try:
        joint = cmds.getAttr(pin + ".cpfPinJoint") if cmds.objExists(pin + ".cpfPinJoint") else None
    except Exception:
        joint = None
    return CPF_long(joint) if joint and cmds.objExists(joint) else None


def CPF_pin_for_joint(joint):
    if not joint or not cmds.objExists(joint):
        return None
    if CPF_is_pin_node(joint):
        return CPF_long(joint)
    try:
        pin = cmds.getAttr(joint + ".cpfPinLocator") if cmds.objExists(joint + ".cpfPinLocator") else None
    except Exception:
        pin = None
    return CPF_long(pin) if pin and cmds.objExists(pin) else None


def CPF_pin_mesh(pin):
    try:
        mesh = cmds.getAttr(pin + ".cpfCurveTransform")
    except Exception:
        mesh = None
    return CPF_long(mesh) if mesh and cmds.objExists(mesh) else None


def CPF_pin_shape(pin):
    try:
        shape = cmds.getAttr(pin + ".cpfCurveShape")
    except Exception:
        shape = None
    return CPF_long(shape) if shape and cmds.objExists(shape) else None


def CPF_pin_mode(pin):
    try:
        mode = cmds.getAttr(pin + ".cpfPointMode") if cmds.objExists(pin + ".cpfPointMode") else None
    except Exception:
        mode = None
    if mode in ("Mesh", "Curve"):
        return mode
    mesh = CPF_pin_mesh(pin)
    return CPF_geometry_mode(mesh) if mesh else "Mesh"


def CPF_skin_clusters(mesh):
    history = cmds.listHistory(mesh, pruneDagObjects=True) or []
    return [n for n in history if cmds.objExists(n) and cmds.nodeType(n) == "skinCluster"]


def CPF_is_pin_weight_skin(skin):
    if not skin or not cmds.objExists(skin) or not CPF_attr_exists(skin, "cpfPinWeightSkin"):
        return False
    try:
        return bool(cmds.getAttr(skin + ".cpfPinWeightSkin"))
    except Exception:
        return True


def CPF_external_skin_clusters(mesh):
    return [skin for skin in CPF_skin_clusters(mesh) if not CPF_is_pin_weight_skin(skin)]


def CPF_skin_meshes(skin):
    meshes = []
    try:
        geoms = cmds.skinCluster(skin, q=True, geometry=True) or []
    except Exception:
        geoms = []
    if not geoms:
        try:
            geoms = cmds.deformer(skin, q=True, geometry=True) or []
        except Exception:
            geoms = []
    for geom in geoms:
        mesh = CPF_mesh_transform_from_item(geom)
        if mesh:
            meshes.append(CPF_long(mesh))
    return list(dict.fromkeys(meshes))


def CPF_pin_nodes_for_mesh(mesh):
    mesh = CPF_long(mesh)
    out = []
    for pin in CPF_all_pin_nodes():
        if CPF_pin_mesh(pin) == mesh:
            out.append(pin)
    return out


def CPF_source_skin_for_pin(mesh, pin):
    joint = CPF_pin_weight_joint(pin)
    if joint:
        external_skin = CPF_external_skin_for_joint(mesh, joint)
        if external_skin:
            return external_skin
    return CPF_pin_weight_skin(mesh)


def CPF_flush_weight_updates():
    global CPF_WEIGHT_UPDATE_SCHEDULED
    skins = list(CPF_WEIGHT_UPDATE_PENDING)
    CPF_WEIGHT_UPDATE_PENDING.clear()
    CPF_WEIGHT_UPDATE_SCHEDULED = False
    updated = set()
    for skin in skins:
        if not skin or not cmds.objExists(skin):
            continue
        for mesh in CPF_skin_meshes(skin):
            pins = CPF_pin_nodes_for_mesh(mesh)
            if not pins:
                continue
            CPF_update_pin_weight_arrays(pins, quiet=True)
            updated.update(pins)
    if updated:
        try:
            cmds.refresh(f=True)
        except Exception:
            pass


def CPF_schedule_weight_update(skin):
    global CPF_WEIGHT_UPDATE_SCHEDULED
    if not skin or not cmds.objExists(skin):
        return
    CPF_WEIGHT_UPDATE_PENDING.add(skin)
    if CPF_WEIGHT_UPDATE_SCHEDULED:
        return
    CPF_WEIGHT_UPDATE_SCHEDULED = True
    try:
        cmds.evalDeferred(CPF_flush_weight_updates)
    except Exception:
        CPF_flush_weight_updates()


def CPF_cleanup_weight_watchers(*a):
    for skin, callback_id in list(CPF_WEIGHT_CALLBACKS.items()):
        if skin and cmds.objExists(skin):
            continue
        try:
            om.MMessage.removeCallback(callback_id)
        except Exception:
            pass
        CPF_WEIGHT_CALLBACKS.pop(skin, None)
        CPF_WEIGHT_JOBS.pop(skin, None)


def CPF_install_weight_update_job(skin):
    skin = CPF_long(skin) if skin and cmds.objExists(skin) else skin
    if not skin or not cmds.objExists(skin):
        return

    callback_id = CPF_WEIGHT_CALLBACKS.get(skin)
    if callback_id:
        return

    def _api_weight_changed(msg, plug, other_plug, client_data, skin_name=skin):
        if not (msg & om.MNodeMessage.kAttributeSet):
            return
        try:
            plug_name = plug.partialName(includeNodeName=False, includeNonMandatoryIndices=True).lower()
        except Exception:
            plug_name = ""
        if plug_name.startswith("wl") or "weightlist" in plug_name:
            CPF_schedule_weight_update(skin_name)

    try:
        sel = om.MSelectionList()
        sel.add(skin)
        callback_id = om.MNodeMessage.addAttributeChangedCallback(sel.getDependNode(0), _api_weight_changed)
        CPF_WEIGHT_CALLBACKS[skin] = callback_id
    except Exception:
        callback_id = None

    job = CPF_WEIGHT_JOBS.get(skin)
    try:
        if isinstance(job, int) and cmds.scriptJob(exists=job):
            return
        if job is True:
            return
    except Exception:
        pass

    def _weight_changed(skin_name=skin):
        CPF_schedule_weight_update(skin_name)

    try:
        job = cmds.scriptJob(
            attributeChange=[skin + ".weightList", _weight_changed],
            disregardIndex=True,
            allChildren=True,
            killWithScene=True,
            compressUndo=True,
        )
        CPF_WEIGHT_JOBS[skin] = job if job is not None else True
    except Exception:
        CPF_WEIGHT_JOBS[skin] = True


def CPF_install_existing_weight_jobs():
    for pin in CPF_all_pin_nodes():
        mesh = CPF_pin_mesh(pin)
        if not mesh:
            continue
        skin = CPF_source_skin_for_pin(mesh, pin)
        if skin:
            CPF_install_weight_update_job(skin)


def CPF_pin_weight_skin(mesh):
    for skin in CPF_skin_clusters(mesh):
        if CPF_is_pin_weight_skin(skin):
            return skin
    return None


def CPF_pin_weight_base_joint(mesh):
    mesh_name = CPF_long(mesh)
    for joint in cmds.ls(type="joint", l=True) or []:
        try:
            if cmds.objExists(joint + ".cpfPinWeightBase") and cmds.getAttr(joint + ".cpfPinWeightBase"):
                if cmds.getAttr(joint + ".cpfMesh") == mesh_name:
                    return joint
        except Exception:
            pass

    grp = CPF_group_pins()
    joint = cmds.createNode("joint", n="%s_root_%s#" % (CPF_TAG, CPF_nshort(mesh, 6)))
    try:
        cmds.parent(joint, grp)
    except Exception:
        pass
    try:
        cmds.setAttr(joint + ".radius", 0.5)
    except Exception:
        pass
    cmds.addAttr(joint, ln="cpfPinWeightBase", at="bool")
    cmds.addAttr(joint, ln="cpfMesh", dt="string")
    cmds.setAttr(joint + ".cpfPinWeightBase", 1)
    cmds.setAttr(joint + ".cpfMesh", mesh_name, type="string")
    return CPF_long(joint)


def CPF_skin_influences(skin):
    try:
        return [CPF_long(i) for i in cmds.skinCluster(skin, q=True, influence=True) or []]
    except Exception:
        return []


def CPF_selected_joint_nodes():
    joints = []
    for item in cmds.ls(sl=True, l=True) or []:
        node = item.split(".", 1)[0]
        if not cmds.objExists(node) or cmds.nodeType(node) != "joint":
            continue
        try:
            if cmds.objExists(node + ".cpfPinWeightBase") and cmds.getAttr(node + ".cpfPinWeightBase"):
                continue
        except Exception:
            pass
        joints.append(CPF_long(node))
    return list(dict.fromkeys(joints))


def CPF_nearest_vertex_index(mesh, world_position):
    points = CPF_mesh_points(mesh, om.MSpace.kWorld)
    if not points:
        return 0
    px, py, pz = world_position
    best_index = 0
    best_distance = None
    for index, point in enumerate(points):
        dx = point[0] - px
        dy = point[1] - py
        dz = point[2] - pz
        distance = (dx * dx) + (dy * dy) + (dz * dz)
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_index = index
    return best_index


def CPF_curve_points(curve, space=om.MSpace.kObject):
    shape = CPF_curve_shape(curve)
    if not shape:
        return []
    try:
        sel = om.MSelectionList()
        sel.add(shape)
        dag = sel.getDagPath(0)
        points = om.MFnNurbsCurve(dag).cvPositions(space)
        return [(p.x, p.y, p.z) for p in points]
    except Exception:
        points = []
        for cv in cmds.ls(curve + ".cv[*]", fl=True) or []:
            try:
                points.append(tuple(cmds.pointPosition(cv, w=(space == om.MSpace.kWorld))))
            except Exception:
                pass
        return points


def CPF_geometry_points(geo, mode=None, space=om.MSpace.kObject):
    mode = mode or CPF_geometry_mode(geo)
    if mode == "Curve":
        return CPF_curve_points(geo, space)
    return CPF_mesh_points(geo, space)


def CPF_nearest_point_index(geo, world_position, mode=None):
    points = CPF_geometry_points(geo, mode, om.MSpace.kWorld)
    if not points:
        return 0
    px, py, pz = world_position
    best_index = 0
    best_distance = None
    for index, point in enumerate(points):
        dx = point[0] - px
        dy = point[1] - py
        dz = point[2] - pz
        distance = (dx * dx) + (dy * dy) + (dz * dz)
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_index = index
    return best_index


def CPF_pin_rest_matrix(pin):
    if cmds.objExists(pin + ".cpfPinRestMatrix"):
        try:
            matrix = cmds.getAttr(pin + ".cpfPinRestMatrix")
            if matrix and isinstance(matrix, (list, tuple)):
                if len(matrix) == 1 and isinstance(matrix[0], (list, tuple)):
                    return list(matrix[0])
                if len(matrix) == 16:
                    return list(matrix)
        except Exception:
            pass
    matrix = CPF_world_matrix(pin)
    CPF_set_matrix_attr(pin, "cpfPinRestMatrix", matrix)
    return matrix


def CPF_mark_joint_as_pin(joint, mesh, shape, mode=None):
    joint = CPF_long(joint)
    mesh = CPF_long(mesh)
    shape = CPF_long(shape)
    mode = mode or CPF_geometry_mode(mesh)
    if not joint or not mesh or not shape:
        return None
    pos = cmds.xform(joint, q=True, ws=True, t=True)
    index = CPF_nearest_point_index(mesh, pos, mode)

    for attr, kind in (
        ("cpfCurvePin", "bool"),
        ("cpfCurveShape", "string"),
        ("cpfCurveTransform", "string"),
        ("cpfCvIndex", "long"),
        ("cpfPointMode", "string"),
        ("cpfPinWeightJoint", "bool"),
        ("cpfPinLocator", "string"),
        ("cpfMesh", "string"),
    ):
        if cmds.objExists(joint + "." + attr):
            continue
        if kind == "bool":
            cmds.addAttr(joint, ln=attr, at="bool")
        elif kind == "long":
            cmds.addAttr(joint, ln=attr, at="long")
        else:
            cmds.addAttr(joint, ln=attr, dt="string")

    cmds.setAttr(joint + ".cpfCurvePin", 1)
    cmds.setAttr(joint + ".cpfCurveShape", shape, type="string")
    cmds.setAttr(joint + ".cpfCurveTransform", mesh, type="string")
    cmds.setAttr(joint + ".cpfCvIndex", int(index))
    cmds.setAttr(joint + ".cpfPointMode", mode, type="string")
    cmds.setAttr(joint + ".cpfPinWeightJoint", 1)
    cmds.setAttr(joint + ".cpfPinLocator", joint, type="string")
    cmds.setAttr(joint + ".cpfMesh", mesh, type="string")

    CPF_ensure_pin_attrs(joint)
    if not cmds.objExists(joint + ".cpfPinRestMatrix"):
        CPF_set_matrix_attr(joint, "cpfPinRestMatrix", CPF_world_matrix(joint))
    CPF_install_pin_delete_job(joint)
    return joint


def CPF_target_nodes_for_joint_pins():
    try:
        _, nodes = CPF_selected_inputs_or_deformers(allow_multiple=True)
    except Exception:
        nodes = []
    nodes = [n for n in nodes if n and cmds.objExists(n)]
    if not nodes:
        inputs = CPF_all_input_nodes()
        if len(inputs) == 1:
            node = CPF_input_deformer(inputs[0])
            if node:
                nodes = [node]
    nodes = list(dict.fromkeys(nodes))
    if not nodes:
        raise RuntimeError("Select the joints plus a Cloak Sim input/mesh, or keep one physics input active from Run Physic.")
    return nodes


def CPF_add_selected_joints_to_physic(*a):
    joints = CPF_selected_joint_nodes()
    if not joints:
        raise RuntimeError("Select one or more joints first.")
    nodes = CPF_target_nodes_for_joint_pins()
    touched = []

    cmds.undoInfo(openChunk=True)
    try:
        for node in nodes:
            mesh = CPF_deformer_mesh(node)
            ctrl = CPF_input_for_deformer(node)
            mode = CPF_input_mode(ctrl) if ctrl else CPF_geometry_mode(mesh)
            shape = CPF_geometry_shape(mesh, mode) if mesh else None
            if not mesh or not shape:
                continue
            marked = [CPF_mark_joint_as_pin(joint, mesh, shape, mode) for joint in joints]
            marked = [joint for joint in marked if joint]
            CPF_connect_pins(node, shape)
            cmds.dgdirty(node)
            touched.append(node)
    finally:
        cmds.undoInfo(closeChunk=True)

    try:
        cmds.refresh(f=True)
    except Exception:
        pass
    if joints:
        cmds.select(joints, r=True)
    print("Added %d selected joint pin(s) to %d physics input(s)." % (len(joints), len(touched)))
    return joints


def CPF_set_joint_pin_weights(mesh, joint, indices):
    return None


def CPF_create_joint_pin_at_vertex(mesh, shape, index, position, mode="Mesh"):
    existing = CPF_find_pin(shape, index)
    if existing:
        return CPF_long(existing)

    grp = CPF_group_pins()
    joint = cmds.createNode("joint", n="%s_pin_%s_%03d#" % (CPF_TAG, CPF_nshort(mesh, 6), int(index)))
    try:
        cmds.xform(joint, ws=True, t=position)
    except Exception:
        pass
    try:
        joint = cmds.parent(joint, grp)[0]
    except Exception:
        pass
    joint = CPF_long(joint)
    try:
        cmds.setAttr(joint + ".radius", 0.35)
    except Exception:
        pass

    CPF_mark_joint_as_pin(joint, mesh, shape, mode)
    try:
        cmds.setAttr(joint + ".cpfCvIndex", int(index))
    except Exception:
        pass
    CPF_set_matrix_attr(joint, "cpfPinRestMatrix", CPF_world_matrix(joint))
    return joint


def CPF_ensure_pin_weight_skin(mesh, joints):
    mesh = CPF_long(mesh)
    joints = [CPF_long(j) for j in joints if j and cmds.objExists(j)]
    skin = CPF_pin_weight_skin(mesh)

    if not skin:
        source_skins = [CPF_external_skin_for_joint(mesh, joint) for joint in joints]
        source_skins = [source for source in source_skins if source]
        if source_skins:
            return source_skins[0]
        external_skins = CPF_external_skin_clusters(mesh)
        if external_skins:
            return external_skins[0]

        base_joint = CPF_pin_weight_base_joint(mesh)
        influences = [base_joint] + joints
        skin = cmds.skinCluster(
            *(influences + [mesh]),
            toSelectedBones=True,
            normalizeWeights=1,
            name=CPF_TAG + "_wskin#"
        )[0]
        cmds.addAttr(skin, ln="cpfPinWeightSkin", at="bool")
        cmds.setAttr(skin + ".cpfPinWeightSkin", 1)
        try:
            cmds.setAttr(skin + ".envelope", 0)
        except Exception:
            pass
        try:
            all_verts = "%s.vtx[0:%d]" % (mesh, CPF_mesh_vtx_count(mesh) - 1)
            values = [(base_joint, 1.0)] + [(joint, 0.0) for joint in joints]
            cmds.skinPercent(skin, all_verts, transformValue=values, normalize=True)
        except Exception:
            pass
        return skin

    base_joint = CPF_pin_weight_base_joint(mesh)
    influences = set(CPF_skin_influences(skin))
    for joint in joints:
        if CPF_long(joint) in influences:
            continue
        try:
            cmds.skinCluster(skin, e=True, addInfluence=joint, weight=0.0)
        except Exception:
            pass
    try:
        cmds.setAttr(skin + ".envelope", 0)
    except Exception:
        pass
    return skin


def CPF_create_pin_weight_joint_for_pin(pin):
    pin = CPF_long(pin)
    if cmds.objExists(pin) and cmds.nodeType(pin) == "joint" and CPF_is_pin_node(pin):
        return pin
    mesh = CPF_pin_mesh(pin)
    shape = CPF_pin_shape(pin)
    if not mesh or not shape:
        raise RuntimeError("Pin has no stored mesh.")

    existing = CPF_pin_weight_joint(pin)
    if existing:
        return existing

    CPF_ensure_pin_attrs(pin)
    joint = cmds.createNode("joint", n="%s_j_%s_%03d#" % (
        CPF_TAG,
        CPF_nshort(mesh, 6),
        int(cmds.getAttr(pin + ".cpfCvIndex")),
    ))
    try:
        matrix = cmds.xform(pin, q=True, ws=True, m=True)
        cmds.xform(joint, ws=True, m=matrix)
    except Exception:
        try:
            cmds.xform(joint, ws=True, t=cmds.xform(pin, q=True, ws=True, t=True))
        except Exception:
            pass
    try:
        joint = cmds.parent(joint, pin)[0]
    except Exception:
        pass
    joint = CPF_long(joint)
    try:
        cmds.setAttr(joint + ".radius", 0.35)
    except Exception:
        pass

    for attr, kind in (
        ("cpfPinWeightJoint", "bool"),
        ("cpfPinLocator", "string"),
        ("cpfPinShape", "string"),
        ("cpfMesh", "string"),
        ("cpfCvIndex", "long"),
    ):
        if cmds.objExists(joint + "." + attr):
            continue
        if kind == "bool":
            cmds.addAttr(joint, ln=attr, at="bool")
        elif kind == "long":
            cmds.addAttr(joint, ln=attr, at="long")
        else:
            cmds.addAttr(joint, ln=attr, dt="string")
    cmds.setAttr(joint + ".cpfPinWeightJoint", 1)
    cmds.setAttr(joint + ".cpfPinLocator", pin, type="string")
    cmds.setAttr(joint + ".cpfPinShape", shape, type="string")
    cmds.setAttr(joint + ".cpfMesh", mesh, type="string")
    cmds.setAttr(joint + ".cpfCvIndex", int(cmds.getAttr(pin + ".cpfCvIndex")))

    if not cmds.objExists(joint + ".cpfPinStrength"):
        cmds.addAttr(joint, ln="cpfPinStrength", nn="Pin Strength", at="double", min=0, max=1, dv=1, k=True)
    try:
        cmds.setAttr(joint + ".cpfPinStrength", float(cmds.getAttr(pin + ".cpfPinStrength")))
    except Exception:
        pass
    try:
        if not cmds.isConnected(joint + ".cpfPinStrength", pin + ".cpfPinStrength"):
            cmds.connectAttr(joint + ".cpfPinStrength", pin + ".cpfPinStrength", f=True)
    except Exception:
        pass

    cmds.setAttr(pin + ".cpfPinJoint", joint, type="string")
    CPF_install_pin_joint_delete_job(joint, pin)
    return joint


def CPF_create_pin_weight_joints(*a):
    if CPF_selected_joint_nodes():
        return CPF_add_selected_joints_to_physic()
    pins = CPF_selected_pin_nodes()
    if not pins:
        selection = cmds.ls(sl=True, l=True) or []
        ids, _ = CPF_vertex_indices_from_selection(selection)
        if ids:
            CPF_add_pin()
            pins = CPF_selected_pin_nodes()
    if not pins:
        raise RuntimeError("Select pin locators, pin joints, or mesh vertices first.")
    joints = [CPF_create_pin_weight_joint_for_pin(pin) for pin in pins]
    CPF_update_pin_weight_arrays(pins)
    cmds.select(joints, r=True)
    print("Created/updated %d pin weight joint(s)." % len(joints))
    return joints


def CPF_skin_weights_for_joint(mesh, skin, joint):
    count = CPF_mesh_vtx_count(mesh)
    if not skin or not joint or count <= 0:
        return []
    weights = []
    for index in range(count):
        try:
            value = cmds.skinPercent(
                skin,
                "%s.vtx[%d]" % (mesh, index),
                q=True,
                transform=joint,
                value=True,
            )
        except Exception:
            value = 0.0
        weights.append(max(0.0, min(float(value or 0.0), 1.0)))
    return weights


def CPF_external_skin_for_joint(mesh, joint):
    joint = CPF_long(joint)
    for skin in CPF_skin_clusters(mesh):
        if CPF_attr_exists(skin, "cpfPinWeightSkin"):
            continue
        try:
            influences = set(CPF_skin_influences(skin))
        except Exception:
            influences = set()
        if joint in influences:
            return skin
    return None


def CPF_pin_source_weights_for_joint(mesh, joint):
    external_skin = CPF_external_skin_for_joint(mesh, joint)
    if external_skin:
        return CPF_skin_weights_for_joint(mesh, external_skin, joint)

    pin_skin = CPF_pin_weight_skin(mesh)
    if pin_skin:
        return CPF_skin_weights_for_joint(mesh, pin_skin, joint)
    return []


def CPF_set_pin_weight_array(node, slot, pin, shape):
    plug = "%s.pinTarget[%d].pinTargetWeights" % (node, slot)
    try:
        cmds.setAttr(plug, [], type="doubleArray")
    except Exception as exc:
        print("Pin weight update skipped:", pin, exc)


def CPF_update_pin_weight_arrays(pins=None, *a, quiet=False):
    pins = pins or CPF_selected_pin_nodes()
    if isinstance(pins, str):
        pins = [pins]
    elif pins and not isinstance(pins, (list, tuple, set)):
        pins = CPF_selected_pin_nodes()
    if not pins:
        pins = []
        for pin in CPF_all_pin_nodes():
            pins.append(pin)
    touched = set()
    for pin in pins:
        mesh = CPF_pin_mesh(pin)
        shape = CPF_pin_shape(pin) or (CPF_mesh_shape(mesh) if mesh else None)
        if not mesh or not shape:
            continue
        for node in CPF_history_deformers(mesh):
            try:
                CPF_connect_pins(node, shape)
                cmds.dgdirty(node)
                touched.add(node)
            except Exception as exc:
                print("Pin weight reconnect skipped:", pin, exc)
    try:
        cmds.refresh(f=True)
    except Exception:
        pass
    if not quiet:
        print("Updated pin bone weights on %d physics input(s)." % len(touched))


def CPF_clear_pin_weight_array(node, slot):
    plug = "%s.pinTarget[%d].pinTargetWeights" % (node, slot)
    try:
        cmds.setAttr(plug, [], type="doubleArray")
    except Exception:
        pass


def CPF_remove_pin_target_slot(node, slot):
    plug = "%s.pinTarget[%d]" % (node, slot)
    try:
        for child in (
            "pinTargetMatrix", "pinTargetRestMatrix", "pinTargetUseRestMatrix",
            "pinTargetStrength", "pinTargetSmooth", "pinTargetWeights",
        ):
            child_plug = "%s.%s" % (plug, child)
            for src in cmds.listConnections(child_plug, s=True, d=False, p=True) or []:
                try:
                    cmds.disconnectAttr(src, child_plug)
                except Exception:
                    pass
    except Exception:
        pass
    try:
        cmds.removeMultiInstance(plug, b=True)
    except Exception:
        pass


def CPF_cleanup_orphan_pin_targets(*a):
    cleaned = 0
    cleared_weights = 0
    for node in cmds.ls(type="cloakSimV2Deformer") or []:
        node_changed = False
        try:
            indices = cmds.getAttr(node + ".pinTarget", multiIndices=True) or []
        except Exception:
            indices = []
        for slot in list(indices):
            matrix_plug = "%s.pinTarget[%d].pinTargetMatrix" % (node, slot)
            try:
                sources = cmds.listConnections(matrix_plug, s=True, d=False, p=False) or []
            except Exception:
                sources = []
            pins = [CPF_long(src) for src in sources if src and cmds.objExists(src) and CPF_is_pin_node(src)]
            if not pins:
                CPF_remove_pin_target_slot(node, slot)
                cleaned += 1
                node_changed = True
                continue

            pin = pins[0]
            stale_joint = False
            try:
                joint_name = cmds.getAttr(pin + ".cpfPinJoint") if cmds.objExists(pin + ".cpfPinJoint") else None
            except Exception:
                joint_name = None
            if joint_name and not cmds.objExists(joint_name):
                stale_joint = True
                try:
                    cmds.setAttr(pin + ".cpfPinJoint", "", type="string")
                except Exception:
                    pass
            if stale_joint or (joint_name and not CPF_pin_weight_joint(pin)):
                CPF_clear_pin_weight_array(node, slot)
                cleared_weights += 1
                node_changed = True

        if node_changed:
            try:
                cmds.dgdirty(node)
            except Exception:
                pass

    for mapping in (CPF_PIN_DELETE_JOBS, CPF_PIN_JOINT_DELETE_JOBS):
        dead = [item for item in mapping if not cmds.objExists(item)]
        for item in dead:
            mapping.pop(item, None)
    if cleaned or cleared_weights:
        try:
            cmds.refresh(f=True)
        except Exception:
            pass
    return cleaned + cleared_weights


def CPF_install_pin_delete_job(pin):
    pin = CPF_long(pin)
    if not pin or not cmds.objExists(pin) or CPF_PIN_DELETE_JOBS.get(pin):
        return

    def _cleanup_deleted_pin():
        CPF_cleanup_orphan_pin_targets()

    try:
        CPF_PIN_DELETE_JOBS[pin] = cmds.scriptJob(
            nodeDeleted=[pin, _cleanup_deleted_pin],
            killWithScene=True,
            compressUndo=True,
        )
    except Exception:
        pass


def CPF_install_pin_joint_delete_job(joint, pin=None):
    joint = CPF_long(joint)
    pin = CPF_long(pin) if pin and cmds.objExists(pin) else CPF_pin_for_joint(joint)
    if not joint or not cmds.objExists(joint) or CPF_PIN_JOINT_DELETE_JOBS.get(joint):
        return

    def _cleanup_deleted_joint():
        if pin and cmds.objExists(pin) and cmds.objExists(pin + ".cpfPinJoint"):
            try:
                cmds.setAttr(pin + ".cpfPinJoint", "", type="string")
            except Exception:
                pass
        CPF_cleanup_orphan_pin_targets()

    try:
        CPF_PIN_JOINT_DELETE_JOBS[joint] = cmds.scriptJob(
            nodeDeleted=[joint, _cleanup_deleted_joint],
            killWithScene=True,
            compressUndo=True,
        )
    except Exception:
        pass


def CPF_install_existing_pin_delete_jobs():
    for pin in CPF_all_pin_nodes():
        CPF_install_pin_delete_job(pin)
        joint = CPF_pin_weight_joint(pin)
        if joint and joint != pin:
            CPF_install_pin_joint_delete_job(joint, pin)
    for joint in cmds.ls(type="joint", l=True) or []:
        try:
            if cmds.objExists(joint + ".cpfPinWeightJoint") and cmds.getAttr(joint + ".cpfPinWeightJoint"):
                CPF_install_pin_joint_delete_job(joint)
        except Exception:
            pass


def CPF_add_pin(*a):
    if CPF_selected_joint_nodes():
        CPF_add_selected_joints_to_physic()
        return
    selection = cmds.ls(sl=True, l=True) or []
    ids, verts = CPF_vertex_indices_from_selection(selection)
    cv_ids, cvs = CPF_cv_indices_from_selection(selection)
    if (not ids or not verts) and (not cv_ids or not cvs):
        raise RuntimeError("Select mesh vertex points or curve CVs first.")

    made = []
    affected = set()
    for v in verts:
        mesh = CPF_mesh_transform_from_item(v)
        shape = CPF_mesh_shape(mesh) if mesh else None
        if not shape:
            continue
        affected.add((mesh, shape))
        index = int(v.rsplit("[", 1)[1].rstrip("]"))
        p = cmds.pointPosition(v, w=True)
        joint = CPF_create_joint_pin_at_vertex(mesh, shape, index, p, "Mesh")
        made.append(joint)
    for cv in cvs:
        curve = CPF_curve_transform_from_item(cv)
        shape = CPF_curve_shape(curve) if curve else None
        if not shape:
            continue
        affected.add((curve, shape))
        index = int(cv.rsplit("[", 1)[1].rstrip("]"))
        p = cmds.pointPosition(cv, w=True)
        joint = CPF_create_joint_pin_at_vertex(curve, shape, index, p, "Curve")
        made.append(joint)
    if made:
        cmds.select(made, r=True)
    for mesh, shape in affected:
        if mesh:
            CPF_reconnect_pins_for_mesh(mesh, shape)
    CPF_update()


def CPF_is_passive(o):
    try:
        is_sphere = bool(cmds.objExists(o + ".cpfPassiveSphere") and cmds.getAttr(o + ".cpfPassiveSphere"))
        is_cylinder = bool(cmds.objExists(o + ".cpfPassiveCylinder") and cmds.getAttr(o + ".cpfPassiveCylinder"))
        return is_sphere or is_cylinder
    except Exception:
        return False


def CPF_is_passive_cylinder(o):
    try:
        return bool(cmds.objExists(o + ".cpfPassiveCylinder") and cmds.getAttr(o + ".cpfPassiveCylinder"))
    except Exception:
        return False


def CPF_all_passive_nodes():
    out = []
    for o in cmds.ls(type="transform", l=True) or []:
        if CPF_is_passive(o):
            out.append(o)
    return out


def CPF_selected_passive_nodes():
    out = []
    for o in CPF_selected_transforms():
        p = o
        while p:
            if CPF_is_passive(p):
                out.append(p)
                break
            parents = cmds.listRelatives(p, p=True, f=True) or []
            p = parents[0] if parents else None
    return list(dict.fromkeys(out))


def CPF_selection_center():
    pts = []
    for s in cmds.ls(sl=True, fl=True, l=True) or []:
        try:
            if ".vtx[" in s or ".cv[" in s:
                pts.append(cmds.pointPosition(s, w=True))
            elif cmds.objExists(s):
                pts.append(cmds.xform(s, q=True, ws=True, rp=True))
        except Exception:
            pass
    if not pts:
        return (0, 0, 0)
    return tuple(sum(p[i] for p in pts) / float(len(pts)) for i in range(3))


def CPF_world_axis_lengths(obj):
    try:
        matrix = cmds.getAttr(obj + ".worldMatrix[0]")
        if isinstance(matrix, (list, tuple)) and len(matrix) == 1 and isinstance(matrix[0], (list, tuple)):
            matrix = matrix[0]
        values = [float(v) for v in matrix]
        return (
            math.sqrt(values[0] * values[0] + values[1] * values[1] + values[2] * values[2]),
            math.sqrt(values[4] * values[4] + values[5] * values[5] + values[6] * values[6]),
            math.sqrt(values[8] * values[8] + values[9] * values[9] + values[10] * values[10]),
        )
    except Exception:
        try:
            scale = cmds.xform(obj, q=True, r=True, s=True)
            return (abs(float(scale[0])), abs(float(scale[1])), abs(float(scale[2])))
        except Exception:
            return (1.0, 1.0, 1.0)


def CPF_passive_cylinder_radius(obj):
    x_len, _, z_len = CPF_world_axis_lengths(obj)
    return max(x_len, z_len, 0.001)


def CPF_passive_sphere_radius(obj):
    x_len, _, _ = CPF_world_axis_lengths(obj)
    return max(x_len, 0.001)


def CPF_add_passive_friction_attr(obj):
    if not cmds.objExists(obj + ".cpfPassiveFriction"):
        cmds.addAttr(obj, ln="cpfPassiveFriction", nn="Friction", at="double", dv=0.0, minValue=0.0, maxValue=1.0, k=True)
    else:
        try:
            cmds.addAttr(obj + ".cpfPassiveFriction", e=True, minValue=0.0, maxValue=1.0)
        except Exception:
            pass
        try:
            value = max(0.0, min(1.0, float(cmds.getAttr(obj + ".cpfPassiveFriction"))))
            cmds.setAttr(obj + ".cpfPassiveFriction", value)
        except Exception:
            pass
    try:
        cmds.setAttr(obj + ".cpfPassiveFriction", lock=False)
    except Exception:
        pass
    try:
        cmds.setAttr(obj + ".cpfPassiveFriction", channelBox=False)
    except Exception:
        pass
    try:
        cmds.setAttr(obj + ".cpfPassiveFriction", keyable=True)
    except Exception:
        pass
    return obj + ".cpfPassiveFriction"


def CPF_make_sphere_scale_uniform(obj):
    old_radius = None
    if cmds.objExists(obj + ".cpfPassiveRadius"):
        try:
            old_radius = float(cmds.getAttr(obj + ".cpfPassiveRadius"))
        except Exception:
            old_radius = None
    try:
        cmds.setAttr(obj + ".sx", lock=False)
        cmds.setAttr(obj + ".sy", lock=False)
        cmds.setAttr(obj + ".sz", lock=False)
    except Exception:
        pass
    for axis in ("sx", "sy", "sz"):
        for src in cmds.listConnections(obj + "." + axis, s=True, d=False, p=True) or []:
            if axis in ("sy", "sz") and src == obj + ".sx":
                continue
            if src.startswith(obj + ".cpfPassive") or axis in ("sy", "sz"):
                try:
                    cmds.disconnectAttr(src, obj + "." + axis)
                except Exception:
                    pass
    if old_radius is not None:
        try:
            cmds.setAttr(obj + ".sx", max(old_radius, 0.001))
        except Exception:
            pass
    for axis in ("sy", "sz"):
        try:
            if not cmds.isConnected(obj + ".sx", obj + "." + axis):
                try:
                    cmds.setAttr(obj + "." + axis, cmds.getAttr(obj + ".sx"))
                except Exception:
                    pass
                cmds.connectAttr(obj + ".sx", obj + "." + axis, f=True)
        except Exception:
            pass
    if cmds.objExists(obj + ".cpfPassiveRadius"):
        try:
            cmds.deleteAttr(obj + ".cpfPassiveRadius")
        except Exception:
            try:
                cmds.setAttr(obj + ".cpfPassiveRadius", keyable=False, channelBox=False)
            except Exception:
                pass


def CPF_make_cylinder_scale_xz_round(obj):
    try:
        cmds.setAttr(obj + ".sy", lock=False)
        cmds.setAttr(obj + ".sz", lock=False)
    except Exception:
        pass
    for attr in ("sy", "sz"):
        for src in cmds.listConnections(obj + "." + attr, s=True, d=False, p=True) or []:
            if attr == "sz" and src == obj + ".sx":
                continue
            try:
                cmds.disconnectAttr(src, obj + "." + attr)
            except Exception:
                pass
    try:
        if not cmds.isConnected(obj + ".sx", obj + ".sz"):
            try:
                cmds.setAttr(obj + ".sz", cmds.getAttr(obj + ".sx"))
            except Exception:
                pass
            cmds.connectAttr(obj + ".sx", obj + ".sz", f=True)
    except Exception:
        pass


def CPF_add_passive_attrs(obj):
    if not cmds.objExists(obj + ".cpfPassiveSphere"):
        cmds.addAttr(obj, ln="cpfPassiveSphere", at="bool")
    cmds.setAttr(obj + ".cpfPassiveSphere", 1)
    CPF_add_passive_friction_attr(obj)
    CPF_make_sphere_scale_uniform(obj)
    CPF_install_passive_delete_job(obj)


def CPF_add_passive_cylinder_attrs(obj):
    if not cmds.objExists(obj + ".cpfPassiveCylinder"):
        cmds.addAttr(obj, ln="cpfPassiveCylinder", at="bool")
    cmds.setAttr(obj + ".cpfPassiveCylinder", 1)
    CPF_add_passive_friction_attr(obj)
    for dst in ("sx", "sy", "sz"):
        for src in cmds.listConnections(obj + "." + dst, s=True, d=False, p=True) or []:
            if src.startswith(obj + ".cpfPassive"):
                try:
                    cmds.disconnectAttr(src, obj + "." + dst)
                except Exception:
                    pass
    for attr in ("cpfPassiveRadius", "cpfPassiveHeight"):
        if cmds.objExists(obj + "." + attr):
            try:
                cmds.setAttr(obj + "." + attr, keyable=False, channelBox=False)
            except Exception:
                pass
    CPF_make_cylinder_scale_xz_round(obj)
    CPF_install_passive_delete_job(obj)


def CPF_remove_passive_slot(node, index):
    plug = "%s.sphereCollider[%d]" % (node, index)
    try:
        for child in ("sphereColMatrix", "sphereColRadius", "sphereColFriction"):
            child_plug = "%s.%s" % (plug, child)
            for src in cmds.listConnections(child_plug, s=True, d=False, p=True) or []:
                try:
                    cmds.disconnectAttr(src, child_plug)
                except Exception:
                    pass
    except Exception:
        pass
    try:
        cmds.removeMultiInstance(plug, b=True)
    except Exception:
        pass


def CPF_remove_passive_cylinder_slot(node, index):
    plug = "%s.cylinderCollider[%d]" % (node, index)
    try:
        for child in ("cylinderColMatrix", "cylinderColFriction"):
            child_plug = "%s.%s" % (plug, child)
            for src in cmds.listConnections(child_plug, s=True, d=False, p=True) or []:
                try:
                    cmds.disconnectAttr(src, child_plug)
                except Exception:
                    pass
    except Exception:
        pass
    try:
        cmds.removeMultiInstance(plug, b=True)
    except Exception:
        pass


def CPF_cleanup_orphan_passive_slots(*a):
    cleaned = 0
    for node in cmds.ls(type="cloakSimV2Deformer") or []:
        node_cleaned = 0
        try:
            indices = cmds.getAttr(node + ".sphereCollider", multiIndices=True) or []
        except Exception:
            indices = []
        for index in list(indices):
            matrix_plug = "%s.sphereCollider[%d].sphereColMatrix" % (node, index)
            try:
                sources = cmds.listConnections(matrix_plug, s=True, d=False, p=False) or []
            except Exception:
                sources = []
            if any(src and cmds.objExists(src) for src in sources):
                continue
            CPF_remove_passive_slot(node, index)
            cleaned += 1
            node_cleaned += 1
        try:
            indices = cmds.getAttr(node + ".cylinderCollider", multiIndices=True) or []
        except Exception:
            indices = []
        for index in list(indices):
            matrix_plug = "%s.cylinderCollider[%d].cylinderColMatrix" % (node, index)
            try:
                sources = cmds.listConnections(matrix_plug, s=True, d=False, p=False) or []
            except Exception:
                sources = []
            if any(src and cmds.objExists(src) for src in sources):
                continue
            CPF_remove_passive_cylinder_slot(node, index)
            cleaned += 1
            node_cleaned += 1
        if node_cleaned:
            try:
                cmds.dgdirty(node)
            except Exception:
                pass
    dead = [passive for passive in CPF_PASSIVE_DELETE_JOBS if not cmds.objExists(passive)]
    for passive in dead:
        CPF_PASSIVE_DELETE_JOBS.pop(passive, None)
    if cleaned:
        try:
            cmds.refresh(f=True)
        except Exception:
            pass
    return cleaned


def CPF_install_passive_delete_job(passive):
    passive = CPF_long(passive)
    if not passive or not cmds.objExists(passive) or CPF_PASSIVE_DELETE_JOBS.get(passive):
        return

    def _cleanup_deleted_passive():
        CPF_cleanup_orphan_passive_slots()

    try:
        CPF_PASSIVE_DELETE_JOBS[passive] = cmds.scriptJob(
            nodeDeleted=[passive, _cleanup_deleted_passive],
            killWithScene=True,
            compressUndo=True,
        )
    except Exception:
        pass


def CPF_install_existing_passive_delete_jobs():
    for passive in CPF_all_passive_nodes():
        CPF_install_passive_delete_job(passive)


def CPF_auto_link_passive_to_nodes(passive, nodes):
    linked = 0
    for node in nodes:
        try:
            linked += len(CPF_connect_passives(node, [passive], append=True))
            cmds.dgdirty(node)
        except Exception as exc:
            print("Passive auto-link skipped:", node, exc)
    if linked:
        try:
            cmds.refresh(f=True)
        except Exception:
            pass
        print("Auto-linked passive to %d physics input(s)." % linked)
    return linked


def CPF_create_passive_sphere(*a):
    target_nodes = CPF_selected_physics_nodes_strict()
    try:
        obj = cmds.polySphere(r=1, sx=16, sy=8, ch=False, n=CPF_TAG + "_col#")[0]
    except Exception:
        obj = cmds.sphere(r=1, ch=False, n=CPF_TAG + "_col#")[0]
    cmds.xform(obj, ws=True, t=CPF_selection_center())
    CPF_add_passive_attrs(obj)
    try:
        shape = (cmds.listRelatives(obj, s=True, ni=True, f=True) or [None])[0]
        cmds.setAttr(shape + ".overrideEnabled", 1)
        cmds.setAttr(shape + ".overrideColor", 9)
    except Exception:
        pass
    if target_nodes:
        CPF_auto_link_passive_to_nodes(obj, target_nodes)
    cmds.select(obj, r=True)
    CPF_update()
    return obj


def CPF_create_passive_cylinder(*a):
    target_nodes = CPF_selected_physics_nodes_strict()
    try:
        obj = cmds.polyCylinder(r=1, h=1, sx=24, sy=1, sz=1, ax=(0, 1, 0), n=CPF_TAG + "_cyl#")[0]
    except Exception:
        obj = cmds.cylinder(r=1, hr=0.5, ax=(0, 1, 0), n=CPF_TAG + "_cyl#")[0]
    cmds.xform(obj, ws=True, t=CPF_selection_center())
    try:
        cmds.setAttr(obj + ".sx", 1.0)
        cmds.setAttr(obj + ".sy", 2.0)
        cmds.setAttr(obj + ".sz", 1.0)
    except Exception:
        pass
    CPF_add_passive_cylinder_attrs(obj)
    try:
        shape = (cmds.listRelatives(obj, s=True, ni=True, f=True) or [None])[0]
        cmds.setAttr(shape + ".overrideEnabled", 1)
        cmds.setAttr(shape + ".overrideColor", 18)
    except Exception:
        pass
    if target_nodes:
        CPF_auto_link_passive_to_nodes(obj, target_nodes)
    cmds.select(obj, r=True)
    CPF_update()
    return obj


def CPF_passive_nodes_for_deformer(node):
    out = []
    try:
        indices = cmds.getAttr(node + ".sphereCollider", multiIndices=True) or []
    except Exception:
        indices = []
    for index in indices:
        try:
            src = cmds.listConnections(
                "%s.sphereCollider[%d].sphereColMatrix" % (node, index),
                s=True,
                d=False,
                p=False,
            ) or []
            out.extend(CPF_long(s) for s in src if s)
        except Exception:
            pass
    try:
        indices = cmds.getAttr(node + ".cylinderCollider", multiIndices=True) or []
    except Exception:
        indices = []
    for index in indices:
        try:
            src = cmds.listConnections(
                "%s.cylinderCollider[%d].cylinderColMatrix" % (node, index),
                s=True,
                d=False,
                p=False,
            ) or []
            out.extend(CPF_long(s) for s in src if s)
        except Exception:
            pass
    return list(dict.fromkeys(out))


def CPF_timeline_min():
    try:
        return float(cmds.playbackOptions(q=True, minTime=True))
    except Exception:
        return 1.0


def CPF_configure_deformer(node):
    try:
        cmds.setAttr(node + ".resetTime", CPF_timeline_min())
    except Exception:
        pass


def CPF_apply_weights(node, mesh, ids, mode="Mesh"):
    count = CPF_geometry_point_count(mesh, mode)
    selected = set(int(i) for i in ids)
    all_selected = len(selected) >= count
    for i in range(count):
        value = 1.0 if all_selected or i in selected else 0.0
        cmds.setAttr("%s.weightList[0].weights[%d]" % (node, i), value)


def CPF_pin_nodes_for_shape(shape):
    out = []
    for n in CPF_all_pin_nodes():
        try:
            if cmds.objExists(n + ".cpfCurvePin") and cmds.getAttr(n + ".cpfCurvePin"):
                if cmds.getAttr(n + ".cpfCurveShape") == shape:
                    out.append(n)
        except Exception:
            pass
    return out


def CPF_connect_pins(node, shape):
    try:
        for index in cmds.getAttr(node + ".pinTarget", multiIndices=True) or []:
            try:
                cmds.removeMultiInstance("%s.pinTarget[%d]" % (node, index), b=True)
            except Exception:
                pass
    except Exception:
        pass
    for slot, pin in enumerate(CPF_pin_nodes_for_shape(shape)):
        try:
            index = int(cmds.getAttr(pin + ".cpfCvIndex"))
            cmds.setAttr("%s.pinTarget[%d].pinTargetIndex" % (node, slot), index)
            cmds.connectAttr(pin + ".worldMatrix[0]", "%s.pinTarget[%d].pinTargetMatrix" % (node, slot), f=True)
            use_rest_matrix = False
            if use_rest_matrix:
                try:
                    cmds.setAttr(
                        "%s.pinTarget[%d].pinTargetRestMatrix" % (node, slot),
                        CPF_pin_rest_matrix(pin),
                        type="matrix",
                    )
                    cmds.setAttr("%s.pinTarget[%d].pinTargetUseRestMatrix" % (node, slot), 1)
                except Exception:
                    pass
            else:
                try:
                    cmds.setAttr("%s.pinTarget[%d].pinTargetUseRestMatrix" % (node, slot), 0)
                except Exception:
                    pass
            if cmds.objExists(pin + ".cpfPinStrength"):
                cmds.connectAttr(pin + ".cpfPinStrength", "%s.pinTarget[%d].pinTargetStrength" % (node, slot), f=True)
            else:
                cmds.setAttr("%s.pinTarget[%d].pinTargetStrength" % (node, slot), 1.0)
            if cmds.objExists(pin + ".cpfPinSmooth"):
                cmds.connectAttr(pin + ".cpfPinSmooth", "%s.pinTarget[%d].pinTargetSmooth" % (node, slot), f=True)
            else:
                cmds.setAttr("%s.pinTarget[%d].pinTargetSmooth" % (node, slot), 0.0)
            CPF_set_pin_weight_array(node, slot, pin, shape)
            cmds.setAttr("%s.weightList[0].weights[%d]" % (node, index), 1.0)
        except Exception as exc:
            print("Pin connect skipped:", pin, exc)


def CPF_reconnect_pins_for_mesh(mesh, shape=None):
    shape = shape or CPF_mesh_shape(mesh)
    if not mesh or not shape:
        return
    for node in CPF_history_deformers(mesh):
        try:
            CPF_connect_pins(node, shape)
            cmds.dgdirty(node)
        except Exception as exc:
            print("Pin reconnect skipped:", node, exc)
    try:
        cmds.refresh(f=True)
    except Exception:
        pass


def CPF_reconnect_existing_pins(*a):
    seen = set()
    for ctrl in CPF_all_input_nodes():
        mesh = CPF_input_mesh(ctrl)
        shape = CPF_input_shape(ctrl) or (CPF_mesh_shape(mesh) if mesh else None)
        if not mesh or not shape or (mesh, shape) in seen:
            continue
        seen.add((mesh, shape))
        CPF_reconnect_pins_for_mesh(mesh, shape)


def CPF_connect_passives(node, passives=None, append=False):
    CPF_cleanup_orphan_passive_slots()
    passives = passives if passives is not None else (CPF_selected_passive_nodes() or CPF_all_passive_nodes())
    passives = [CPF_long(p) for p in passives if p and cmds.objExists(p)]
    existing = set(CPF_passive_nodes_for_deformer(node)) if append else set()
    ctrl = CPF_input_for_deformer(node)
    mode = CPF_input_mode(ctrl) if ctrl else CPF_geometry_mode(CPF_deformer_mesh(node))

    def _auto_collision_radius(radius):
        radius_plug = CPF_driven_or_self_plug(node, "collisionRadius")
        current_radius = float(cmds.getAttr(radius_plug))
        if mode == "Curve":
            old_auto = max(radius * 0.04, 0.001)
            if current_radius <= old_auto + 1.0e-6:
                CPF_set_plug(radius_plug, 0.0)
            return
        CPF_set_plug(radius_plug, max(current_radius, radius * 0.04, 0.001))

    try:
        used_slots = set(cmds.getAttr(node + ".sphereCollider", multiIndices=True) or [])
    except Exception:
        used_slots = set()
    try:
        used_cylinder_slots = set(cmds.getAttr(node + ".cylinderCollider", multiIndices=True) or [])
    except Exception:
        used_cylinder_slots = set()
    slot = (max(used_slots) + 1) if append and used_slots else 0
    cylinder_slot = (max(used_cylinder_slots) + 1) if append and used_cylinder_slots else 0
    connected = []
    for passive in passives:
        CPF_install_passive_delete_job(passive)
        if append and CPF_long(passive) in existing:
            continue
        is_cylinder = CPF_is_passive_cylinder(passive)
        if is_cylinder:
            if not cmds.objExists(node + ".cylinderCollider"):
                continue
            CPF_add_passive_cylinder_attrs(passive)
            while cylinder_slot in used_cylinder_slots:
                cylinder_slot += 1
            try:
                cmds.connectAttr(
                    passive + ".worldMatrix[0]",
                    "%s.cylinderCollider[%d].cylinderColMatrix" % (node, cylinder_slot),
                    f=True,
                )
                friction_plug = "%s.cylinderCollider[%d].cylinderColFriction" % (node, cylinder_slot)
                try:
                    if cmds.objExists(passive + ".cpfPassiveFriction"):
                        cmds.connectAttr(passive + ".cpfPassiveFriction", friction_plug, f=True)
                    else:
                        cmds.setAttr(friction_plug, 0.0)
                except Exception:
                    pass
                used_cylinder_slots.add(cylinder_slot)
                connected.append(passive)
                radius = CPF_passive_cylinder_radius(passive)
                try:
                    _auto_collision_radius(radius)
                except Exception as radius_exc:
                    print("Passive cylinder radius update skipped:", passive, radius_exc)
                cylinder_slot += 1
            except Exception as exc:
                print("Passive cylinder connect skipped:", passive, exc)
        else:
            CPF_add_passive_attrs(passive)
            while slot in used_slots:
                slot += 1
            try:
                cmds.connectAttr(passive + ".worldMatrix[0]", "%s.sphereCollider[%d].sphereColMatrix" % (node, slot), f=True)
                cmds.setAttr("%s.sphereCollider[%d].sphereColRadius" % (node, slot), 1.0)
                friction_plug = "%s.sphereCollider[%d].sphereColFriction" % (node, slot)
                try:
                    if cmds.objExists(passive + ".cpfPassiveFriction"):
                        cmds.connectAttr(passive + ".cpfPassiveFriction", friction_plug, f=True)
                    else:
                        cmds.setAttr(friction_plug, 0.0)
                except Exception:
                    pass
                used_slots.add(slot)
                connected.append(passive)
                radius = CPF_passive_sphere_radius(passive)
                try:
                    _auto_collision_radius(radius)
                except Exception as radius_exc:
                    print("Passive radius update skipped:", passive, radius_exc)
                slot += 1
            except Exception as exc:
                print("Passive connect skipped:", passive, exc)
    return connected


def CPF_add_selected_passives_to_selected_inputs(*a):
    passives = CPF_selected_passive_nodes()
    if not passives:
        raise RuntimeError("Select at least one Cloak Sim passive sphere or cylinder.")
    _, nodes = CPF_selected_inputs_or_deformers(allow_multiple=True)
    if not nodes:
        raise RuntimeError("Select a Cloak Sim input object, deformer node, or mesh with a physics input.")
    total = 0
    for node in nodes:
        linked = CPF_connect_passives(node, passives, append=True)
        total += len(linked)
        try:
            cmds.dgdirty(node)
        except Exception:
            pass
    try:
        cmds.refresh(f=True)
    except Exception:
        pass
    CPF_update()
    print("Added %d passive collider link(s) to %d physics input(s)." % (total, len(nodes)))


def CPF_is_wind(o):
    try:
        return bool(cmds.objExists(o + ".cpfWindLight") and cmds.getAttr(o + ".cpfWindLight"))
    except Exception:
        return False


def CPF_all_wind_nodes():
    out = []
    for o in cmds.ls(type="transform", l=True) or []:
        if CPF_is_wind(o):
            out.append(o)
    return out


def CPF_selected_wind_nodes():
    out = []
    for o in cmds.ls(sl=True, l=True) or []:
        node = o.split(".", 1)[0]
        if cmds.objExists(node) and cmds.nodeType(node) == "directionalLight":
            parents = cmds.listRelatives(node, p=True, f=True) or []
            node = parents[0] if parents else node
        p = node
        while p:
            if CPF_is_wind(p):
                out.append(p)
                break
            parents = cmds.listRelatives(p, p=True, f=True) or []
            p = parents[0] if parents else None
    return list(dict.fromkeys(out))


def CPF_add_wind_attr(obj, attr, nice, kind="double", default=0.0, min_value=None):
    if cmds.objExists(obj + "." + attr):
        return
    kwargs = {"ln": attr, "nn": nice, "k": True}
    if kind == "bool":
        kwargs.update({"at": "bool", "dv": bool(default)})
    elif kind == "long":
        kwargs.update({"at": "long", "dv": int(default)})
    else:
        kwargs.update({"at": "double", "dv": float(default)})
    if min_value is not None:
        kwargs["minValue"] = min_value
    cmds.addAttr(obj, **kwargs)


def CPF_add_wind_attrs(obj):
    if not cmds.objExists(obj + ".cpfWindLight"):
        cmds.addAttr(obj, ln="cpfWindLight", at="bool")
    cmds.setAttr(obj + ".cpfWindLight", 1)
    try:
        cmds.setAttr(obj + ".cpfWindLight", keyable=False, channelBox=False)
    except Exception:
        pass
    CPF_add_wind_attr(obj, "cpfWindEnable", "Enable", kind="bool", default=False)
    CPF_add_wind_attr(obj, "cpfWindFactor", "Wind Factor", default=10.0, min_value=0.0)
    CPF_add_wind_attr(obj, "cpfWindEnableTurbulence", "Enable Turbulence", kind="bool", default=True)
    CPF_add_wind_attr(obj, "cpfWindTurbulenceSeed", "Turbulence Seed", kind="long", default=0)
    CPF_add_wind_attr(obj, "cpfWindTurbulenceStrength", "Turbulence Strength", default=10.0, min_value=0.0)
    CPF_add_wind_attr(obj, "cpfWindTurbulenceVectorChangeScale", "Turbulence Vector Change Scale", default=0.05, min_value=0.0)
    CPF_add_wind_attr(obj, "cpfWindTurbulenceVectorChangeMax", "Turbulence Vector Change Max", default=0.1, min_value=0.0)
    CPF_install_wind_delete_job(obj)


def CPF_auto_link_wind_to_nodes(wind, nodes):
    linked = 0
    for node in nodes:
        try:
            linked += len(CPF_connect_winds(node, [wind], append=True))
            cmds.dgdirty(node)
        except Exception as exc:
            print("Wind auto-link skipped:", node, exc)
    if linked:
        try:
            cmds.refresh(f=True)
        except Exception:
            pass
        print("Auto-linked wind to %d physics input(s)." % linked)
    return linked


def CPF_create_wind_light(*a):
    target_nodes = CPF_selected_physics_nodes_strict()
    obj = cmds.createNode("transform", n=CPF_TAG + "_wind#")
    shape = cmds.createNode("directionalLight", n=CPF_TAG + "_windShape#", p=obj)
    cmds.xform(obj, ws=True, t=CPF_selection_center())
    try:
        cmds.setAttr(obj + ".sx", 1)
        cmds.setAttr(obj + ".sy", 1)
        cmds.setAttr(obj + ".sz", 1)
        cmds.setAttr(shape + ".locatorScale", 100)
    except Exception:
        pass
    try:
        cmds.setAttr(shape + ".color", 0.35, 0.65, 1.0, type="double3")
        cmds.setAttr(shape + ".intensity", 0.5)
    except Exception:
        pass
    CPF_add_wind_attrs(obj)
    if target_nodes:
        CPF_auto_link_wind_to_nodes(obj, target_nodes)
    cmds.select(obj, r=True)
    CPF_update()
    return obj


def CPF_remove_wind_slot(node, index):
    plug = "%s.windField[%d]" % (node, index)
    try:
        for child in (
            "windMatrix", "windEnable", "windFactor", "windEnableTurbulence",
            "windTurbulenceSeed", "windTurbulenceStrength",
            "windTurbulenceVectorChangeScale", "windTurbulenceVectorChangeMax",
        ):
            child_plug = "%s.%s" % (plug, child)
            for src in cmds.listConnections(child_plug, s=True, d=False, p=True) or []:
                try:
                    cmds.disconnectAttr(src, child_plug)
                except Exception:
                    pass
    except Exception:
        pass
    try:
        cmds.removeMultiInstance(plug, b=True)
    except Exception:
        pass


def CPF_cleanup_orphan_wind_slots(*a):
    cleaned = 0
    for node in cmds.ls(type="cloakSimV2Deformer") or []:
        try:
            indices = cmds.getAttr(node + ".windField", multiIndices=True) or []
        except Exception:
            indices = []
        node_cleaned = 0
        for index in list(indices):
            matrix_plug = "%s.windField[%d].windMatrix" % (node, index)
            try:
                sources = cmds.listConnections(matrix_plug, s=True, d=False, p=False) or []
            except Exception:
                sources = []
            if any(src and cmds.objExists(src) for src in sources):
                continue
            CPF_remove_wind_slot(node, index)
            cleaned += 1
            node_cleaned += 1
        if node_cleaned:
            try:
                cmds.dgdirty(node)
            except Exception:
                pass
    dead = [wind for wind in CPF_WIND_DELETE_JOBS if not cmds.objExists(wind)]
    for wind in dead:
        CPF_WIND_DELETE_JOBS.pop(wind, None)
    if cleaned:
        try:
            cmds.refresh(f=True)
        except Exception:
            pass
    return cleaned


def CPF_install_wind_delete_job(wind):
    wind = CPF_long(wind)
    if not wind or not cmds.objExists(wind) or CPF_WIND_DELETE_JOBS.get(wind):
        return

    def _cleanup_deleted_wind():
        CPF_cleanup_orphan_wind_slots()

    try:
        CPF_WIND_DELETE_JOBS[wind] = cmds.scriptJob(
            nodeDeleted=[wind, _cleanup_deleted_wind],
            killWithScene=True,
            compressUndo=True,
        )
    except Exception:
        pass


def CPF_install_existing_wind_delete_jobs():
    for wind in CPF_all_wind_nodes():
        CPF_install_wind_delete_job(wind)


def CPF_wind_nodes_for_deformer(node):
    out = []
    try:
        indices = cmds.getAttr(node + ".windField", multiIndices=True) or []
    except Exception:
        indices = []
    for index in indices:
        try:
            src = cmds.listConnections(
                "%s.windField[%d].windMatrix" % (node, index),
                s=True,
                d=False,
                p=False,
            ) or []
            out.extend(CPF_long(s) for s in src if s)
        except Exception:
            pass
    return list(dict.fromkeys(out))


def CPF_connect_winds(node, winds=None, append=False):
    CPF_cleanup_orphan_wind_slots()
    if not cmds.objExists(node + ".windField"):
        return []
    winds = winds if winds is not None else (CPF_selected_wind_nodes() or CPF_all_wind_nodes())
    winds = [CPF_long(w) for w in winds if w and cmds.objExists(w)]
    existing = set(CPF_wind_nodes_for_deformer(node)) if append else set()
    try:
        used_slots = set(cmds.getAttr(node + ".windField", multiIndices=True) or [])
    except Exception:
        used_slots = set()
    slot = (max(used_slots) + 1) if append and used_slots else 0
    connected = []
    attr_map = (
        ("cpfWindEnable", "windEnable"),
        ("cpfWindFactor", "windFactor"),
        ("cpfWindEnableTurbulence", "windEnableTurbulence"),
        ("cpfWindTurbulenceSeed", "windTurbulenceSeed"),
        ("cpfWindTurbulenceStrength", "windTurbulenceStrength"),
        ("cpfWindTurbulenceVectorChangeScale", "windTurbulenceVectorChangeScale"),
        ("cpfWindTurbulenceVectorChangeMax", "windTurbulenceVectorChangeMax"),
    )
    for wind in winds:
        CPF_add_wind_attrs(wind)
        if append and CPF_long(wind) in existing:
            continue
        while slot in used_slots:
            slot += 1
        try:
            cmds.connectAttr(wind + ".worldMatrix[0]", "%s.windField[%d].windMatrix" % (node, slot), f=True)
            for src_attr, dst_attr in attr_map:
                if cmds.objExists(wind + "." + src_attr):
                    cmds.connectAttr(wind + "." + src_attr, "%s.windField[%d].%s" % (node, slot, dst_attr), f=True)
            used_slots.add(slot)
            connected.append(wind)
            slot += 1
        except Exception as exc:
            print("Wind connect skipped:", wind, exc)
    return connected


def CPF_add_selected_winds_to_selected_inputs(*a):
    winds = CPF_selected_wind_nodes()
    if not winds:
        raise RuntimeError("Select at least one Cloak Sim wind light.")
    _, nodes = CPF_selected_inputs_or_deformers(allow_multiple=True)
    if not nodes:
        raise RuntimeError("Select a Cloak Sim input object, deformer node, or mesh with a physics input.")
    total = 0
    for node in nodes:
        linked = CPF_connect_winds(node, winds, append=True)
        total += len(linked)
        try:
            cmds.dgdirty(node)
        except Exception:
            pass
    try:
        cmds.refresh(f=True)
    except Exception:
        pass
    CPF_update()
    print("Added %d wind light link(s) to %d physics input(s)." % (total, len(nodes)))


def CPF_group_followers():
    if not cmds.objExists(CPF_FOLLOW_GRP):
        cmds.group(em=True, n=CPF_FOLLOW_GRP)
        for attr, value in (
            ("tx", 0.0), ("ty", 0.0), ("tz", 0.0),
            ("rx", 0.0), ("ry", 0.0), ("rz", 0.0),
            ("sx", 1.0), ("sy", 1.0), ("sz", 1.0),
        ):
            try:
                cmds.setAttr(CPF_FOLLOW_GRP + "." + attr, value)
                cmds.setAttr(CPF_FOLLOW_GRP + "." + attr, keyable=False, channelBox=False, lock=True)
            except Exception:
                pass
        try:
            cmds.setAttr(CPF_FOLLOW_GRP + ".v", keyable=False, channelBox=False)
        except Exception:
            pass
    return CPF_long(CPF_FOLLOW_GRP)


def CPF_dag_transform_from_item(item):
    node = item.split(".", 1)[0]
    if not cmds.objExists(node):
        return None
    if cmds.nodeType(node) in ("transform", "joint"):
        return CPF_long(node)
    parents = cmds.listRelatives(node, p=True, f=True) or []
    return CPF_long(parents[0]) if parents else None


def CPF_dag_depth(node):
    try:
        return CPF_long(node).count("|")
    except Exception:
        return 0


def CPF_is_mesh_follower(node):
    try:
        return bool(cmds.objExists(node + ".cpfMeshFollower") and cmds.getAttr(node + ".cpfMeshFollower"))
    except Exception:
        return False


def CPF_all_mesh_followers():
    out = []
    for node_type in ("transform", "joint"):
        for node in cmds.ls(type=node_type, l=True) or []:
            if CPF_is_mesh_follower(node):
                out.append(CPF_long(node))
    return list(dict.fromkeys(out))


def CPF_selected_mesh_followers():
    out = []
    for item in cmds.ls(sl=True, l=True) or []:
        node = CPF_dag_transform_from_item(item)
        if node and CPF_is_mesh_follower(node):
            out.append(node)
    return list(dict.fromkeys(out))


def CPF_add_double3_attr(node, attr, nice=None, keyable=False):
    if cmds.objExists(node + "." + attr):
        return
    kwargs = {"ln": attr, "at": "double3"}
    if nice:
        kwargs["nn"] = nice
    cmds.addAttr(node, **kwargs)
    for axis in "XYZ":
        child = attr + axis
        child_kwargs = {"ln": child, "at": "double", "p": attr, "k": bool(keyable)}
        cmds.addAttr(node, **child_kwargs)


def CPF_get_double3_attr(node, attr, default=(0.0, 0.0, 0.0)):
    try:
        value = cmds.getAttr(node + "." + attr)
    except Exception:
        return tuple(default)
    if isinstance(value, (list, tuple)):
        if len(value) == 1 and isinstance(value[0], (list, tuple)) and len(value[0]) >= 3:
            return (float(value[0][0]), float(value[0][1]), float(value[0][2]))
        if len(value) >= 3:
            return (float(value[0]), float(value[1]), float(value[2]))
    return tuple(default)


def CPF_set_double3_attr(node, attr, value):
    CPF_add_double3_attr(node, attr)
    cmds.setAttr(node + "." + attr, float(value[0]), float(value[1]), float(value[2]), type="double3")


def CPF_follower_mesh(follower):
    try:
        mesh = cmds.getAttr(follower + ".cpfFollowMesh")
    except Exception:
        mesh = None
    return CPF_long(mesh) if mesh and cmds.objExists(mesh) else None


def CPF_follower_shape(follower):
    try:
        shape = cmds.getAttr(follower + ".cpfFollowShape")
    except Exception:
        shape = None
    return CPF_long(shape) if shape and cmds.objExists(shape) else None


def CPF_follower_mode(follower):
    try:
        if cmds.objExists(follower + ".cpfFollowMode"):
            return cmds.getAttr(follower + ".cpfFollowMode")
    except Exception:
        pass
    return "python"


def CPF_follower_rig_nodes(follower):
    try:
        data = cmds.getAttr(follower + ".cpfFollowRigNodes") if cmds.objExists(follower + ".cpfFollowRigNodes") else "[]"
        nodes = json.loads(data or "[]")
    except Exception:
        nodes = []
    return [CPF_long(n) for n in nodes if n and cmds.objExists(n)]


def CPF_follower_rig_node(follower, role):
    attr = "cpfFollow" + role
    try:
        node = cmds.getAttr(follower + "." + attr) if cmds.objExists(follower + "." + attr) else None
    except Exception:
        node = None
    return CPF_long(node) if node and cmds.objExists(node) else None


def CPF_set_hidden_string_attr(node, attr, value):
    if not cmds.objExists(node + "." + attr):
        cmds.addAttr(node, ln=attr, dt="string")
    cmds.setAttr(node + "." + attr, value or "", type="string")
    try:
        cmds.setAttr(node + "." + attr, keyable=False, channelBox=False)
    except Exception:
        pass


def CPF_mark_follower_helper(node, owner):
    if not node or not cmds.objExists(node):
        return
    if not cmds.objExists(node + ".cpfMeshFollowerHelper"):
        cmds.addAttr(node, ln="cpfMeshFollowerHelper", at="bool")
    cmds.setAttr(node + ".cpfMeshFollowerHelper", 1)
    CPF_set_hidden_string_attr(node, "cpfFollowerOwner", owner)
    if not cmds.objExists(node + ".cpfFollowerOwnerMessage"):
        cmds.addAttr(node, ln="cpfFollowerOwnerMessage", at="message")
    try:
        if owner and cmds.objExists(owner) and not cmds.isConnected(owner + ".message", node + ".cpfFollowerOwnerMessage"):
            cmds.connectAttr(owner + ".message", node + ".cpfFollowerOwnerMessage", f=True)
    except Exception:
        pass


def CPF_hide_locator_transform_channels(locator):
    try:
        cmds.setAttr(locator + ".visibility", 0)
    except Exception:
        pass
    for attr in (
        "tx", "ty", "tz", "rx", "ry", "rz",
        "sx", "sy", "sz", "v",
    ):
        if not cmds.objExists(locator + "." + attr):
            continue
        try:
            cmds.setAttr(locator + "." + attr, keyable=False, channelBox=False)
        except Exception:
            pass


def CPF_prepare_follower_offset_locator(locator):
    try:
        cmds.setAttr(locator + ".visibility", 1)
    except Exception:
        pass
    for attr in ("tx", "ty", "tz", "rx", "ry", "rz"):
        if not cmds.objExists(locator + "." + attr):
            continue
        try:
            cmds.setAttr(locator + "." + attr, lock=False)
        except Exception:
            pass
        try:
            cmds.setAttr(locator + "." + attr, keyable=True)
        except Exception:
            pass
    for attr in ("sx", "sy", "sz", "v"):
        if not cmds.objExists(locator + "." + attr):
            continue
        try:
            cmds.setAttr(locator + "." + attr, keyable=False, channelBox=False)
        except Exception:
            pass


def CPF_closest_uv_on_mesh(mesh, world_position):
    shape = CPF_mesh_shape(mesh)
    if not shape:
        return 0.0, 0.0, tuple(world_position)
    cp = None
    try:
        cp = cmds.createNode("closestPointOnMesh", n=CPF_TAG + "_cpm#")
        cmds.connectAttr(shape + ".worldMesh[0]", cp + ".inMesh", f=True)
        cmds.connectAttr(shape + ".worldMatrix[0]", cp + ".inputMatrix", f=True)
        cmds.setAttr(cp + ".inPosition", float(world_position[0]), float(world_position[1]), float(world_position[2]), type="double3")
        u = float(cmds.getAttr(cp + ".parameterU"))
        v = float(cmds.getAttr(cp + ".parameterV"))
        pos = cmds.getAttr(cp + ".position")
        if isinstance(pos, (list, tuple)) and pos:
            pos = pos[0]
        else:
            pos = world_position
        return u, v, (float(pos[0]), float(pos[1]), float(pos[2]))
    finally:
        if cp and cmds.objExists(cp):
            try:
                cmds.delete(cp)
            except Exception:
                pass


def CPF_create_follicle_on_mesh(mesh, world_position, name_hint):
    shape = CPF_mesh_shape(mesh)
    if not shape:
        raise RuntimeError("Selected mesh has no mesh shape.")
    u, v, surface_pos = CPF_closest_uv_on_mesh(mesh, world_position)
    fol_shape = cmds.createNode("follicle", n="%s_frvShape_%s#" % (CPF_TAG, CPF_nshort(name_hint, 8)))
    fol_tr = cmds.listRelatives(fol_shape, p=True, f=True)[0]
    fol_tr = cmds.rename(fol_tr, "%s_frv_%s#" % (CPF_TAG, CPF_nshort(name_hint, 8)))
    fol_shape = (cmds.listRelatives(fol_tr, s=True, ni=True, f=True) or [fol_shape])[0]
    cmds.connectAttr(shape + ".outMesh", fol_shape + ".inputMesh", f=True)
    cmds.connectAttr(shape + ".worldMatrix[0]", fol_shape + ".inputWorldMatrix", f=True)
    cmds.connectAttr(fol_shape + ".outTranslate", fol_tr + ".translate", f=True)
    cmds.connectAttr(fol_shape + ".outRotate", fol_tr + ".rotate", f=True)
    cmds.setAttr(fol_shape + ".parameterU", u)
    cmds.setAttr(fol_shape + ".parameterV", v)
    try:
        cmds.setAttr(fol_tr + ".visibility", 0)
    except Exception:
        pass
    try:
        cmds.dgeval(fol_tr + ".translate")
    except Exception:
        pass
    return CPF_long(fol_tr), CPF_long(fol_shape), surface_pos


def CPF_add_mesh_follower_attrs(
    locator, mesh, source, index, rest_position, offset,
    rig_nodes=None, rig_roles=None, mode="multiVertexNode",
    follower_node=None, follower_slot=None,
):
    locator = CPF_long(locator)
    mesh = CPF_long(mesh)
    shape = CPF_mesh_shape(mesh)
    source = CPF_long(source) if source and cmds.objExists(source) else ""

    if not cmds.objExists(locator + ".cpfMeshFollower"):
        cmds.addAttr(locator, ln="cpfMeshFollower", at="bool")
    cmds.setAttr(locator + ".cpfMeshFollower", 1)
    try:
        cmds.setAttr(locator + ".cpfMeshFollower", keyable=False, channelBox=False)
    except Exception:
        pass

    for attr in (
        "cpfFollowMesh", "cpfFollowShape", "cpfFollowSource", "cpfFollowMode",
        "cpfFollowNode", "cpfFollowDrivenObject", "cpfFollowParentConstraint",
        "cpfFollowFollicle", "cpfFollowFollicleShape", "cpfFollowRestSurface",
        "cpfFollowDriver", "cpfFollowReverse", "cpfFollowPointConstraint",
        "cpfFollowOrientConstraint", "cpfFollowPairBlend", "cpfFollowRestDistances",
        "cpfFollowDriveGroup", "cpfFollowOriginalParent", "cpfFollowRigNodes",
    ):
        if not cmds.objExists(locator + "." + attr):
            cmds.addAttr(locator, ln=attr, dt="string")
    uses_backend_slot = mode in ("multiVertexNode", "radiusVertex")
    show_vertex = mode == "multiVertexNode"
    show_radius = mode in ("multiVertexNode", "radiusVertex")
    show_rotate = mode in ("multiVertexNode", "radiusVertex")

    if uses_backend_slot and not cmds.objExists(locator + ".cpfFollowSlot"):
        cmds.addAttr(locator, ln="cpfFollowSlot", at="long")
    if uses_backend_slot and not cmds.objExists(locator + ".cpfFollowVertex"):
        cmds.addAttr(locator, ln="cpfFollowVertex", nn="Follow Vertex", at="long", dv=int(index), k=True)
    if show_radius and not cmds.objExists(locator + ".cpfFollowRadius"):
        radius_default = CPF_FOLLOW_RADIUS_DEFAULT if mode == "radiusVertex" else 0.0
        cmds.addAttr(locator, ln="cpfFollowRadius", nn="Follow Radius", at="double", minValue=0.0, dv=radius_default, k=True)
    if not cmds.objExists(locator + ".cpfFollowStrength"):
        cmds.addAttr(locator, ln="cpfFollowStrength", nn="Follow Translate", at="double", minValue=0.0, maxValue=1.0, dv=1.0, k=True)
    if show_rotate and not cmds.objExists(locator + ".cpfFollowRotate"):
        rotate_default = 1.0 if mode == "radiusVertex" else 0.0
        cmds.addAttr(locator, ln="cpfFollowRotate", nn="Follow Rotate", at="double", minValue=0.0, maxValue=1.0, dv=rotate_default, k=True)
    if mode == "radiusVertex":
        for attr in ("cpfFollowSlot", "cpfFollowVertex"):
            try:
                cmds.setAttr(locator + "." + attr, keyable=False, channelBox=False)
            except Exception:
                pass

    CPF_set_double3_attr(locator, "cpfFollowRestPosition", rest_position)
    CPF_set_double3_attr(locator, "cpfFollowOffset", offset)
    for attr in ("cpfFollowRestPosition", "cpfFollowOffset"):
        try:
            cmds.setAttr(locator + "." + attr, keyable=False, channelBox=False)
            for axis in "XYZ":
                cmds.setAttr(locator + "." + attr + axis, keyable=False, channelBox=False)
        except Exception:
            pass

    cmds.setAttr(locator + ".cpfFollowMesh", mesh, type="string")
    cmds.setAttr(locator + ".cpfFollowShape", shape or "", type="string")
    cmds.setAttr(locator + ".cpfFollowSource", source, type="string")
    cmds.setAttr(locator + ".cpfFollowDrivenObject", source, type="string")
    cmds.setAttr(locator + ".cpfFollowMode", mode, type="string")
    cmds.setAttr(locator + ".cpfFollowNode", follower_node or "", type="string")
    if cmds.objExists(locator + ".cpfFollowVertex"):
        cmds.setAttr(locator + ".cpfFollowVertex", int(index))
    if follower_slot is not None and cmds.objExists(locator + ".cpfFollowSlot"):
        cmds.setAttr(locator + ".cpfFollowSlot", int(follower_slot))
    rig_nodes = rig_nodes or []
    rig_roles = rig_roles or {}
    cmds.setAttr(locator + ".cpfFollowRigNodes", json.dumps(rig_nodes), type="string")
    for role, node in rig_roles.items():
        attr = "cpfFollow" + role
        if cmds.objExists(locator + "." + attr):
            cmds.setAttr(locator + "." + attr, node or "", type="string")
    for attr in (
        "cpfFollowMesh", "cpfFollowShape", "cpfFollowSource", "cpfFollowMode",
        "cpfFollowNode", "cpfFollowDrivenObject", "cpfFollowParentConstraint",
        "cpfFollowFollicle", "cpfFollowFollicleShape", "cpfFollowRestSurface",
        "cpfFollowDriver", "cpfFollowReverse", "cpfFollowPointConstraint",
        "cpfFollowOrientConstraint", "cpfFollowPairBlend", "cpfFollowRestDistances",
        "cpfFollowDriveGroup", "cpfFollowOriginalParent", "cpfFollowRigNodes",
    ):
        try:
            cmds.setAttr(locator + "." + attr, keyable=False, channelBox=False)
        except Exception:
            pass


def CPF_weighted_follower_center(points, index, radius):
    if not points:
        return (0.0, 0.0, 0.0)
    index = max(0, min(int(index), len(points) - 1))
    center = points[index]
    radius = max(0.0, float(radius))
    if radius <= 1e-8:
        return center

    r2 = radius * radius
    sx = sy = sz = sw = 0.0
    for point in points:
        dx = point[0] - center[0]
        dy = point[1] - center[1]
        dz = point[2] - center[2]
        d2 = (dx * dx) + (dy * dy) + (dz * dz)
        if d2 > r2:
            continue
        d = d2 ** 0.5
        weight = max(0.0001, 1.0 - (d / radius))
        sx += point[0] * weight
        sy += point[1] * weight
        sz += point[2] * weight
        sw += weight
    if sw <= 1e-8:
        return center
    return (sx / sw, sy / sw, sz / sw)


def CPF_create_mesh_follower_rivet(mesh, obj, index, rest_position, points):
    fol_tr, fol_shape, surface_pos = CPF_create_follicle_on_mesh(mesh, rest_position, obj)
    fol_tr = CPF_long(fol_tr)
    fol_shape = (cmds.listRelatives(fol_tr, s=True, ni=True, f=True) or [fol_shape])[0]
    try:
        if cmds.objExists(fol_tr + ".hiddenInOutliner"):
            cmds.setAttr(fol_tr + ".hiddenInOutliner", 1)
    except Exception:
        pass

    locator = cmds.spaceLocator(n="%s_fol_%s#" % (CPF_TAG, CPF_nshort(obj, 8)))[0]
    locator = CPF_long(locator)
    try:
        cmds.xform(locator, ws=True, t=surface_pos)
        cmds.xform(locator, ws=True, ro=cmds.xform(fol_tr, q=True, ws=True, ro=True))
    except Exception:
        cmds.xform(locator, ws=True, t=surface_pos)
    try:
        shape = (cmds.listRelatives(locator, s=True, ni=True, f=True) or [None])[0]
        cmds.setAttr(shape + ".localScaleX", 0.35)
        cmds.setAttr(shape + ".localScaleY", 0.35)
        cmds.setAttr(shape + ".localScaleZ", 0.35)
        cmds.setAttr(shape + ".overrideEnabled", 1)
        cmds.setAttr(shape + ".overrideColor", 17)
    except Exception:
        pass
    CPF_hide_locator_transform_channels(locator)

    blend = CPF_long(cmds.createNode("pairBlend", n="%s_friv_%s#" % (CPF_TAG, CPF_nshort(obj, 8))))
    try:
        cmds.setAttr(blend + ".rotInterpolation", 1)
    except Exception:
        pass
    try:
        cmds.setAttr(blend + ".inTranslate1", surface_pos[0], surface_pos[1], surface_pos[2], type="double3")
    except Exception:
        for axis, value in zip("XYZ", surface_pos):
            try:
                cmds.setAttr(blend + ".inTranslate" + axis + "1", float(value))
            except Exception:
                pass
    try:
        rest_rot = cmds.xform(fol_tr, q=True, ws=True, ro=True)
    except Exception:
        rest_rot = (0.0, 0.0, 0.0)
    for axis, value in zip("XYZ", rest_rot):
        try:
            cmds.setAttr(blend + ".inRotate" + axis + "1", float(value))
        except Exception:
            pass
    for src_attr, dst_attr in (("tx", "inTranslateX2"), ("ty", "inTranslateY2"), ("tz", "inTranslateZ2")):
        try:
            cmds.connectAttr(fol_tr + "." + src_attr, blend + "." + dst_attr, f=True)
        except Exception as exc:
            print("Rivet follower translate connect skipped:", locator, src_attr, exc)
    for src_attr, dst_attr in (("rx", "inRotateX2"), ("ry", "inRotateY2"), ("rz", "inRotateZ2")):
        try:
            cmds.connectAttr(fol_tr + "." + src_attr, blend + "." + dst_attr, f=True)
        except Exception as exc:
            print("Rivet follower rotate connect skipped:", locator, src_attr, exc)
    for src_attr, dst_attr in (("outTranslateX", "tx"), ("outTranslateY", "ty"), ("outTranslateZ", "tz")):
        try:
            cmds.connectAttr(blend + "." + src_attr, locator + "." + dst_attr, f=True)
        except Exception as exc:
            print("Rivet follower locator translate connect skipped:", locator, src_attr, exc)
    for src_attr, dst_attr in (("outRotateX", "rx"), ("outRotateY", "ry"), ("outRotateZ", "rz")):
        try:
            cmds.connectAttr(blend + "." + src_attr, locator + "." + dst_attr, f=True)
        except Exception as exc:
            print("Rivet follower locator rotate connect skipped:", locator, src_attr, exc)

    offset = (
        float(rest_position[0]) - float(surface_pos[0]),
        float(rest_position[1]) - float(surface_pos[1]),
        float(rest_position[2]) - float(surface_pos[2]),
    )

    constraint = None
    if obj and cmds.objExists(obj):
        try:
            constraint = cmds.parentConstraint(locator, obj, mo=True, n="%s_fcon_%s#" % (CPF_TAG, CPF_nshort(obj, 8)))[0]
            try:
                if cmds.objExists(constraint + ".hiddenInOutliner"):
                    cmds.setAttr(constraint + ".hiddenInOutliner", 1)
            except Exception:
                pass
            CPF_mark_follower_helper(constraint, locator)
        except Exception as exc:
            print("Rivet follower object constraint skipped:", obj, exc)

    rig_nodes = [fol_tr, fol_shape, blend]
    if constraint:
        rig_nodes.append(constraint)
    rig_roles = {
        "Follicle": CPF_long(fol_tr),
        "FollicleShape": CPF_long(fol_shape),
        "PairBlend": CPF_long(blend),
        "ParentConstraint": CPF_long(constraint) if constraint else "",
    }

    CPF_add_mesh_follower_attrs(
        locator, mesh, obj, index, rest_position, offset,
        rig_nodes=rig_nodes, rig_roles=rig_roles, mode="nearestRivet",
    )
    try:
        cmds.connectAttr(locator + ".cpfFollowStrength", blend + ".weight", f=True)
    except Exception:
        pass
    try:
        if constraint and cmds.objExists(locator + ".cpfFollowParentConstraint"):
            cmds.setAttr(locator + ".cpfFollowParentConstraint", constraint, type="string")
    except Exception:
        pass

    for node in rig_nodes:
        CPF_mark_follower_helper(node, locator)

    CPF_install_mesh_follower_jobs(locator)
    return CPF_long(locator)


def CPF_refresh_mesh_follower_rivet(follower):
    if not follower or not cmds.objExists(follower):
        return False
    mode = CPF_follower_mode(follower)
    if mode == "nearestRivet":
        return True
    if mode != "rivet":
        return False
    mesh = CPF_follower_mesh(follower)
    fol_shape = CPF_follower_rig_node(follower, "FollicleShape")
    if not mesh or not fol_shape:
        return False
    try:
        points = CPF_mesh_points(mesh, om.MSpace.kWorld)
        if not points:
            return False
        index = int(cmds.getAttr(follower + ".cpfFollowVertex"))
        radius = float(cmds.getAttr(follower + ".cpfFollowRadius"))
        center = CPF_weighted_follower_center(points, index, radius)
        u, v, _ = CPF_closest_uv_on_mesh(mesh, center)
        cmds.setAttr(fol_shape + ".parameterU", u)
        cmds.setAttr(fol_shape + ".parameterV", v)
        return True
    except Exception as exc:
        print("Mesh follower rivet refresh skipped:", follower, exc)
    return False


def CPF_set_int_array_attr(plug, values):
    values = [int(v) for v in values]
    cmds.setAttr(plug, values, type="Int32Array")


def CPF_set_double_array_attr(plug, values):
    values = [float(v) for v in values]
    cmds.setAttr(plug, values, type="doubleArray")


def CPF_mesh_follower_node(follower):
    try:
        node = cmds.getAttr(follower + ".cpfFollowNode") if cmds.objExists(follower + ".cpfFollowNode") else None
    except Exception:
        node = None
    return CPF_long(node) if node and cmds.objExists(node) else None


def CPF_mesh_follower_slot(follower):
    try:
        return int(cmds.getAttr(follower + ".cpfFollowSlot"))
    except Exception:
        return None


def CPF_is_mesh_follower_backend(node):
    try:
        return bool(cmds.objExists(node + ".cpfMeshFollowerBackend") and cmds.getAttr(node + ".cpfMeshFollowerBackend"))
    except Exception:
        return False


def CPF_all_mesh_follower_backends():
    return [CPF_long(n) for n in cmds.ls(type="cloakSimV2FollowerNode", l=True) or []]


def CPF_mesh_follower_backend_for_mesh(mesh, create=True):
    mesh = CPF_long(mesh)
    shape = CPF_mesh_shape(mesh)
    if not mesh or not shape:
        return None
    for node in CPF_all_mesh_follower_backends():
        try:
            stored = cmds.getAttr(node + ".cpfFollowMesh") if cmds.objExists(node + ".cpfFollowMesh") else None
            if stored and CPF_long(stored) == mesh:
                return node
        except Exception:
            pass
    if not create:
        return None

    CPF_load_plugin()
    try:
        node = cmds.createNode("cloakSimV2FollowerNode", n="%s_fnode_%s#" % (CPF_TAG, CPF_nshort(mesh, 8)))
    except Exception as exc:
        raise RuntimeError("Could not create cloakSimV2FollowerNode. Restart Maya and run the latest package. Maya said: %s" % exc)

    if not cmds.objExists(node + ".cpfMeshFollowerBackend"):
        cmds.addAttr(node, ln="cpfMeshFollowerBackend", at="bool")
    cmds.setAttr(node + ".cpfMeshFollowerBackend", 1)
    CPF_set_hidden_string_attr(node, "cpfFollowMesh", mesh)

    try:
        cmds.connectAttr(shape + ".outMesh", node + ".inputMesh", f=True)
    except Exception:
        try:
            cmds.connectAttr(shape + ".worldMesh[0]", node + ".inputMesh", f=True)
        except Exception as exc:
            print("Mesh follower node mesh connect skipped:", node, exc)
    try:
        cmds.connectAttr(mesh + ".worldMatrix[0]", node + ".inputMatrix", f=True)
    except Exception as exc:
        print("Mesh follower node matrix connect skipped:", node, exc)
    return CPF_long(node)


def CPF_next_mesh_follower_slot(node):
    used = set()
    for attr in (
        "followerIndices",
        "outputTranslateX", "outputTranslateY", "outputTranslateZ",
        "outputRotateX", "outputRotateY", "outputRotateZ",
    ):
        try:
            used.update(cmds.getAttr(node + "." + attr, multiIndices=True) or [])
        except Exception:
            pass
    slot = 0
    while slot in used:
        slot += 1
    return slot


def CPF_follower_vertex_weights(mesh, index, radius, points=None):
    points = points or CPF_mesh_points(mesh, om.MSpace.kWorld)
    if not points:
        return [int(index)], [1.0]
    index = max(0, min(int(index), len(points) - 1))
    radius = max(0.0, float(radius))
    if radius <= 1.0e-8:
        return [index], [1.0]

    center = points[index]
    r2 = radius * radius
    ids = []
    weights = []
    for i, point in enumerate(points):
        dx = point[0] - center[0]
        dy = point[1] - center[1]
        dz = point[2] - center[2]
        d2 = (dx * dx) + (dy * dy) + (dz * dz)
        if d2 > r2:
            continue
        ids.append(i)
        weights.append(max(0.0001, math.exp(-0.5 * (d2 / r2))))
    if not ids:
        return [index], [1.0]
    if index in ids and ids[0] != index:
        center_pos = ids.index(index)
        ids.insert(0, ids.pop(center_pos))
        weights.insert(0, weights.pop(center_pos))
    return ids, weights


def CPF_radius_vertex_rest_distances(points, index):
    if not points:
        return []
    index = max(0, min(int(index), len(points) - 1))
    center = points[index]
    out = []
    for point in points:
        dx = float(point[0]) - float(center[0])
        dy = float(point[1]) - float(center[1])
        dz = float(point[2]) - float(center[2])
        out.append((dx * dx) + (dy * dy) + (dz * dz))
    return out


def CPF_store_radius_vertex_rest_distances(follower, distances):
    try:
        if not cmds.objExists(follower + ".cpfFollowRestDistances"):
            cmds.addAttr(follower, ln="cpfFollowRestDistances", dt="string")
        cmds.setAttr(follower + ".cpfFollowRestDistances", json.dumps([float(v) for v in distances]), type="string")
        cmds.setAttr(follower + ".cpfFollowRestDistances", keyable=False, channelBox=False)
    except Exception:
        pass


def CPF_get_radius_vertex_rest_distances(follower):
    try:
        data = cmds.getAttr(follower + ".cpfFollowRestDistances") if cmds.objExists(follower + ".cpfFollowRestDistances") else ""
        values = json.loads(data or "[]")
        return [float(v) for v in values]
    except Exception:
        return []


def CPF_follower_vertex_weights_from_distances(index, radius, distances):
    if not distances:
        return [int(index)], [1.0]
    index = max(0, min(int(index), len(distances) - 1))
    radius = max(0.0, float(radius))
    if radius <= 1.0e-8:
        return [index], [1.0]
    r2 = radius * radius
    ids = []
    weights = []
    for i, d2 in enumerate(distances):
        d2 = float(d2)
        if d2 > r2:
            continue
        ids.append(i)
        weights.append(max(0.0001, math.exp(-0.5 * (d2 / r2))))
    if not ids:
        return [index], [1.0]
    if index in ids and ids[0] != index:
        center_pos = ids.index(index)
        ids.insert(0, ids.pop(center_pos))
        weights.insert(0, weights.pop(center_pos))
    return ids, weights


def CPF_weighted_center_from_ids(points, ids, weights):
    if not points or not ids:
        return (0.0, 0.0, 0.0)
    sx = sy = sz = sw = 0.0
    for i, point_index in enumerate(ids):
        if point_index < 0 or point_index >= len(points):
            continue
        weight = float(weights[i]) if i < len(weights) else 1.0
        if weight <= 1.0e-8:
            continue
        point = points[point_index]
        sx += float(point[0]) * weight
        sy += float(point[1]) * weight
        sz += float(point[2]) * weight
        sw += weight
    if sw <= 1.0e-8:
        fallback = points[max(0, min(int(ids[0]), len(points) - 1))]
        return (float(fallback[0]), float(fallback[1]), float(fallback[2]))
    return (sx / sw, sy / sw, sz / sw)


def CPF_radius_vertex_rest_vectors(points, ids, weights):
    if not points or not ids:
        return []
    center = CPF_weighted_center_from_ids(points, ids, weights)
    out = []
    for point_index in ids:
        if point_index < 0 or point_index >= len(points):
            out.extend((0.0, 0.0, 0.0))
            continue
        point = points[point_index]
        out.extend((
            float(point[0]) - float(center[0]),
            float(point[1]) - float(center[1]),
            float(point[2]) - float(center[2]),
        ))
    return out


def CPF_set_mesh_follower_rotation_offset(node, slot, rotation_offset):
    try:
        cmds.setAttr(
            "%s.followerRotationOffset[%d]" % (node, slot),
            float(rotation_offset[0]), float(rotation_offset[1]), float(rotation_offset[2]),
            type="double3",
        )
    except Exception:
        pass


def CPF_set_mesh_follower_rest_rotation(node, slot, rest_rotation):
    try:
        cmds.setAttr(
            "%s.followerRestRotation[%d]" % (node, slot),
            float(rest_rotation[0]), float(rest_rotation[1]), float(rest_rotation[2]),
            type="double3",
        )
    except Exception:
        pass


def CPF_short_angle_delta_deg(start, end):
    return ((float(end) - float(start) + 180.0) % 360.0) - 180.0


def CPF_mesh_follower_output_rotation(node, slot):
    out = []
    for attr in ("outputRotateX", "outputRotateY", "outputRotateZ"):
        try:
            out.append(float(cmds.getAttr("%s.%s[%d]" % (node, attr, slot))))
        except Exception:
            out.append(0.0)
    return tuple(out)


def CPF_mesh_follower_sync_rotation_offset(node, slot, target_rotation_deg):
    target_rotation_rad = tuple(math.radians(float(value)) for value in target_rotation_deg)
    zero = (0.0, 0.0, 0.0)
    CPF_set_mesh_follower_rotation_offset(node, slot, zero)
    CPF_set_mesh_follower_rest_rotation(node, slot, zero)
    try:
        cmds.dgdirty(node)
        cmds.dgeval("%s.outputRotateX[%d]" % (node, slot))
        cmds.dgeval("%s.outputRotateY[%d]" % (node, slot))
        cmds.dgeval("%s.outputRotateZ[%d]" % (node, slot))
    except Exception:
        pass
    rest_frame = tuple(math.radians(value) for value in CPF_mesh_follower_output_rotation(node, slot))
    CPF_set_mesh_follower_rotation_offset(node, slot, rest_frame)
    CPF_set_mesh_follower_rest_rotation(node, slot, target_rotation_rad)
    return rest_frame


def CPF_transform_rotation(transform):
    try:
        value = cmds.xform(transform, q=True, ws=True, ro=True)
        return (float(value[0]), float(value[1]), float(value[2]))
    except Exception:
        return (0.0, 0.0, 0.0)


def CPF_set_mesh_follower_node_slot(
    node, slot, mesh, index, radius, rest_position, offset,
    points=None, rotation_offset=None, rest_rotation=None, rotation_strength=None,
    ids_weights=None, rest_vectors=None,
):
    if ids_weights:
        ids, weights = ids_weights
    else:
        ids, weights = CPF_follower_vertex_weights(mesh, index, radius, points=points)
    CPF_set_int_array_attr("%s.followerIndices[%d]" % (node, slot), ids)
    CPF_set_double_array_attr("%s.followerWeights[%d]" % (node, slot), weights)
    if rest_vectors is not None:
        CPF_set_double_array_attr("%s.followerRestVectors[%d]" % (node, slot), rest_vectors)
    cmds.setAttr("%s.followerRestPosition[%d]" % (node, slot), rest_position[0], rest_position[1], rest_position[2], type="double3")
    cmds.setAttr("%s.followerOffset[%d]" % (node, slot), offset[0], offset[1], offset[2], type="double3")
    if rotation_offset is not None:
        CPF_set_mesh_follower_rotation_offset(node, slot, rotation_offset)
    if rest_rotation is not None:
        CPF_set_mesh_follower_rest_rotation(node, slot, rest_rotation)
    if rotation_strength is not None:
        try:
            cmds.setAttr("%s.followerRotationStrength[%d]" % (node, slot), float(rotation_strength))
        except Exception:
            pass
    try:
        cmds.dgdirty(node)
    except Exception:
        pass
    return ids, weights


def CPF_create_mesh_follower_multi_node(mesh, obj, index, rest_position, points):
    backend = CPF_mesh_follower_backend_for_mesh(mesh, create=True)
    if not backend:
        raise RuntimeError("Could not create mesh follower backend node.")
    slot = CPF_next_mesh_follower_slot(backend)
    zero = (0.0, 0.0, 0.0)
    try:
        rest_rotation = cmds.xform(obj, q=True, ws=True, ro=True)
    except Exception:
        rest_rotation = (0.0, 0.0, 0.0)
    rest_rotation_rad = tuple(math.radians(float(value)) for value in rest_rotation)

    locator = cmds.spaceLocator(n="%s_fol_%s#" % (CPF_TAG, CPF_nshort(obj, 8)))[0]
    locator = CPF_long(locator)
    cmds.xform(locator, ws=True, t=rest_position)
    try:
        cmds.xform(locator, ws=True, ro=rest_rotation)
    except Exception:
        pass
    try:
        shape = (cmds.listRelatives(locator, s=True, ni=True, f=True) or [None])[0]
        cmds.setAttr(shape + ".localScaleX", 0.35)
        cmds.setAttr(shape + ".localScaleY", 0.35)
        cmds.setAttr(shape + ".localScaleZ", 0.35)
        cmds.setAttr(shape + ".overrideEnabled", 1)
        cmds.setAttr(shape + ".overrideColor", 17)
    except Exception:
        pass

    CPF_add_mesh_follower_attrs(
        locator, mesh, obj, index, rest_position, zero,
        rig_nodes=[], rig_roles={}, mode="multiVertexNode",
        follower_node=backend, follower_slot=slot,
    )
    ids, weights = CPF_follower_vertex_weights(mesh, index, 0.0, points=points)
    center = CPF_weighted_center_from_ids(points, ids, weights)
    offset = (
        float(rest_position[0]) - float(center[0]),
        float(rest_position[1]) - float(center[1]),
        float(rest_position[2]) - float(center[2]),
    )
    CPF_set_mesh_follower_node_slot(
        backend, slot, mesh, index, 0.0, rest_position, offset,
        points=points, rotation_offset=zero, rest_rotation=rest_rotation_rad, rotation_strength=1.0,
    )
    try:
        cmds.setAttr("%s.followerStrength[%d]" % (backend, slot), 1.0)
    except Exception:
        pass
    CPF_mesh_follower_sync_rotation_offset(backend, slot, rest_rotation)
    CPF_set_mesh_follower_rest_rotation(backend, slot, rest_rotation_rad)

    blend = CPF_long(cmds.createNode("pairBlend", n="%s_fblend_%s#" % (CPF_TAG, CPF_nshort(obj, 8))))
    try:
        cmds.setAttr(blend + ".rotInterpolation", 1)
    except Exception:
        pass
    try:
        cmds.setAttr(blend + ".inTranslate1", rest_position[0], rest_position[1], rest_position[2], type="double3")
    except Exception:
        for axis, value in zip("XYZ", rest_position):
            try:
                cmds.setAttr(blend + ".inTranslate1" + axis, float(value))
            except Exception:
                pass
    for axis, value in zip("XYZ", rest_rotation):
        try:
            cmds.setAttr(blend + ".inRotate" + axis + "1", float(value))
        except Exception:
            pass

    try:
        cmds.connectAttr(locator + ".cpfFollowStrength", blend + ".weight", f=True)
    except Exception:
        pass
    try:
        cmds.connectAttr(locator + ".cpfFollowRotate", "%s.followerRotationStrength[%d]" % (backend, slot), f=True)
    except Exception:
        pass
    for src_attr, dst_attr in (("outputTranslateX", "inTranslateX2"), ("outputTranslateY", "inTranslateY2"), ("outputTranslateZ", "inTranslateZ2")):
        try:
            cmds.connectAttr("%s.%s[%d]" % (backend, src_attr, slot), blend + "." + dst_attr, f=True)
        except Exception as exc:
            print("Mesh follower output connect skipped:", blend, src_attr, exc)
    for src_attr, dst_attr in (("outputRotateX", "inRotateX2"), ("outputRotateY", "inRotateY2"), ("outputRotateZ", "inRotateZ2")):
        try:
            cmds.connectAttr("%s.%s[%d]" % (backend, src_attr, slot), blend + "." + dst_attr, f=True)
        except Exception as exc:
            print("Mesh follower rotate connect skipped:", blend, src_attr, exc)
    for src_attr, dst_attr in (("outTranslateX", "tx"), ("outTranslateY", "ty"), ("outTranslateZ", "tz")):
        try:
            cmds.connectAttr(blend + "." + src_attr, locator + "." + dst_attr, f=True)
        except Exception as exc:
            print("Mesh follower locator translate connect skipped:", locator, src_attr, exc)
    for src_attr, dst_attr in (("outRotateX", "rx"), ("outRotateY", "ry"), ("outRotateZ", "rz")):
        try:
            cmds.connectAttr(blend + "." + src_attr, locator + "." + dst_attr, f=True)
        except Exception as exc:
            print("Mesh follower locator rotate connect skipped:", locator, src_attr, exc)
    try:
        cmds.dgeval(locator + ".worldMatrix[0]")
    except Exception:
        pass
    constraint = None
    if obj and cmds.objExists(obj):
        try:
            constraint = cmds.parentConstraint(locator, obj, mo=True, n="%s_fcon_%s#" % (CPF_TAG, CPF_nshort(obj, 8)))[0]
            CPF_mark_follower_helper(constraint, locator)
            cmds.setAttr(locator + ".cpfFollowParentConstraint", constraint, type="string")
        except Exception as exc:
            print("Mesh follower object constraint skipped:", obj, exc)
    rig_nodes = [blend]
    if constraint:
        rig_nodes.append(constraint)
    CPF_mark_follower_helper(blend, locator)
    cmds.setAttr(locator + ".cpfFollowRigNodes", json.dumps(rig_nodes), type="string")
    try:
        cmds.setAttr(locator + ".cpfFollowPairBlend", blend, type="string")
    except Exception:
        pass
    CPF_install_mesh_follower_jobs(locator)
    return locator


def CPF_create_mesh_follower_radius_vertex(mesh, obj, index, rest_position, points):
    backend = CPF_mesh_follower_backend_for_mesh(mesh, create=True)
    if not backend:
        raise RuntimeError("Could not create mesh follower backend node.")
    slot = CPF_next_mesh_follower_slot(backend)
    zero = (0.0, 0.0, 0.0)
    default_radius = CPF_FOLLOW_RADIUS_DEFAULT
    follower_group = CPF_group_followers()

    try:
        _, _, surface_pos = CPF_closest_uv_on_mesh(mesh, rest_position)
    except Exception:
        surface_pos = rest_position

    try:
        rest_rotation = cmds.xform(obj, q=True, ws=True, ro=True)
    except Exception:
        rest_rotation = (0.0, 0.0, 0.0)
        pass
    rest_rotation_rad = tuple(math.radians(float(value)) for value in rest_rotation)

    drive_group = cmds.createNode("transform", n="%s_fg_%s#" % (CPF_TAG, CPF_nshort(obj, 8)))
    drive_group = CPF_long(drive_group)
    try:
        cmds.xform(drive_group, ws=True, t=surface_pos)
        cmds.xform(drive_group, ws=True, ro=rest_rotation)
    except Exception:
        pass
    try:
        drive_group = CPF_long(cmds.parent(drive_group, follower_group)[0])
    except Exception:
        pass
    for attr in ("sx", "sy", "sz", "v"):
        try:
            cmds.setAttr(drive_group + "." + attr, keyable=False, channelBox=False)
        except Exception:
            pass

    locator = cmds.spaceLocator(n="%s_fol_%s#" % (CPF_TAG, CPF_nshort(obj, 8)))[0]
    locator = CPF_long(locator)
    cmds.xform(locator, ws=True, t=surface_pos)
    try:
        cmds.xform(locator, ws=True, ro=rest_rotation)
    except Exception:
        pass
    try:
        shape = (cmds.listRelatives(locator, s=True, ni=True, f=True) or [None])[0]
        cmds.setAttr(shape + ".localScaleX", 0.35)
        cmds.setAttr(shape + ".localScaleY", 0.35)
        cmds.setAttr(shape + ".localScaleZ", 0.35)
        cmds.setAttr(shape + ".overrideEnabled", 1)
        cmds.setAttr(shape + ".overrideColor", 17)
    except Exception:
        pass
    try:
        locator = CPF_long(cmds.parent(locator, drive_group)[0])
        cmds.setAttr(locator + ".tx", 0.0)
        cmds.setAttr(locator + ".ty", 0.0)
        cmds.setAttr(locator + ".tz", 0.0)
        cmds.setAttr(locator + ".rx", 0.0)
        cmds.setAttr(locator + ".ry", 0.0)
        cmds.setAttr(locator + ".rz", 0.0)
    except Exception:
        pass
    CPF_prepare_follower_offset_locator(locator)

    ids, weights = CPF_follower_vertex_weights(mesh, index, default_radius, points=points)
    center = CPF_weighted_center_from_ids(points, ids, weights)
    offset = (
        float(surface_pos[0]) - float(center[0]),
        float(surface_pos[1]) - float(center[1]),
        float(surface_pos[2]) - float(center[2]),
    )

    CPF_add_mesh_follower_attrs(
        locator, mesh, obj, index, surface_pos, offset,
        rig_nodes=[], rig_roles={"DriveGroup": drive_group}, mode="radiusVertex",
        follower_node=backend, follower_slot=slot,
    )
    try:
        cmds.setAttr(locator + ".cpfFollowRadius", default_radius)
    except Exception:
        pass
    CPF_store_radius_vertex_rest_distances(locator, CPF_radius_vertex_rest_distances(points, index))
    CPF_set_mesh_follower_node_slot(
        backend, slot, mesh, index, default_radius, surface_pos, offset,
        points=points, rotation_offset=zero, rest_rotation=rest_rotation_rad, rotation_strength=1.0,
        rest_vectors=CPF_radius_vertex_rest_vectors(points, ids, weights),
    )
    CPF_mesh_follower_sync_rotation_offset(backend, slot, rest_rotation)
    try:
        cmds.connectAttr(locator + ".cpfFollowStrength", "%s.followerStrength[%d]" % (backend, slot), f=True)
    except Exception:
        pass
    try:
        cmds.connectAttr(locator + ".cpfFollowRotate", "%s.followerRotationStrength[%d]" % (backend, slot), f=True)
    except Exception:
        pass
    for src_attr, dst_attr in (("outputTranslateX", "tx"), ("outputTranslateY", "ty"), ("outputTranslateZ", "tz")):
        try:
            cmds.connectAttr("%s.%s[%d]" % (backend, src_attr, slot), drive_group + "." + dst_attr, f=True)
        except Exception as exc:
            print("Radius follower group translate connect skipped:", locator, src_attr, exc)
    for src_attr, dst_attr in (("outputRotateX", "rx"), ("outputRotateY", "ry"), ("outputRotateZ", "rz")):
        try:
            cmds.connectAttr("%s.%s[%d]" % (backend, src_attr, slot), drive_group + "." + dst_attr, f=True)
        except Exception as exc:
            print("Radius follower group rotate connect skipped:", locator, src_attr, exc)

    constraint = None
    original_parent = ""
    if obj and cmds.objExists(obj):
        try:
            original_parent = (cmds.listRelatives(obj, p=True, f=True) or [""])[0] or ""
        except Exception:
            original_parent = ""
        try:
            constraint = cmds.parentConstraint(locator, obj, mo=True, n="%s_fcon_%s#" % (CPF_TAG, CPF_nshort(obj, 8)))[0]
            cmds.setAttr(locator + ".cpfFollowOriginalParent", original_parent, type="string")
            cmds.setAttr(locator + ".cpfFollowParentConstraint", constraint, type="string")
            CPF_mark_follower_helper(constraint, locator)
        except Exception as exc:
            print("Radius follower object constraint skipped:", obj, exc)

    rig_nodes = [drive_group]
    if constraint:
        rig_nodes.append(constraint)
    cmds.setAttr(locator + ".cpfFollowRigNodes", json.dumps(rig_nodes), type="string")
    rig_roles = {
        "DriveGroup": CPF_long(drive_group) if drive_group else "",
        "Follicle": "",
        "FollicleShape": "",
    }
    for role, node in rig_roles.items():
        attr = "cpfFollow" + role
        if node and cmds.objExists(locator + "." + attr):
            try:
                cmds.setAttr(locator + "." + attr, node, type="string")
            except Exception:
                pass
    for node in rig_nodes:
        CPF_mark_follower_helper(node, locator)
    CPF_install_mesh_follower_jobs(locator)
    return locator


def CPF_mesh_follower_rig_named(follower, token, node_type=None):
    for node in CPF_follower_rig_nodes(follower):
        if not node or not cmds.objExists(node):
            continue
        if token not in CPF_short(node):
            continue
        if node_type and cmds.nodeType(node) != node_type:
            continue
        return node
    return None


def CPF_store_mesh_follower_rig_nodes(follower, nodes):
    nodes = [CPF_long(n) for n in nodes if n and cmds.objExists(n)]
    try:
        cmds.setAttr(follower + ".cpfFollowRigNodes", json.dumps(nodes), type="string")
    except Exception:
        pass


def CPF_mesh_follower_pair_blend(follower):
    pair_blend = CPF_mesh_follower_rig_named(follower, "_fblend_", "pairBlend")
    if pair_blend:
        return pair_blend
    return CPF_follower_rig_node(follower, "PairBlend")


def CPF_mesh_follower_drive_group(follower):
    group = CPF_follower_rig_node(follower, "DriveGroup")
    if group:
        return group
    parent = (cmds.listRelatives(follower, p=True, f=True) or [None])[0]
    if parent and cmds.objExists(parent + ".cpfMeshFollowerHelper"):
        try:
            owner = cmds.getAttr(parent + ".cpfFollowerOwner") if cmds.objExists(parent + ".cpfFollowerOwner") else ""
            if owner and CPF_long(owner) == CPF_long(follower):
                return CPF_long(parent)
        except Exception:
            pass
    return None


def CPF_restore_driven_parent_from_locator(driven, locator, original_parent=""):
    driven = CPF_long(driven) if driven and cmds.objExists(driven) else None
    locator = CPF_long(locator) if locator and cmds.objExists(locator) else locator
    if not driven and locator and cmds.objExists(locator):
        for child in cmds.listRelatives(locator, c=True, f=True) or []:
            try:
                if cmds.nodeType(child) in ("transform", "joint"):
                    driven = CPF_long(child)
                    break
            except Exception:
                pass
    if not driven:
        return False
    if not locator:
        return False
    try:
        current_parent = (cmds.listRelatives(driven, p=True, f=True) or [None])[0]
    except Exception:
        current_parent = None
    if CPF_long(current_parent) != CPF_long(locator):
        return False
    try:
        matrix = cmds.xform(driven, q=True, ws=True, m=True)
    except Exception:
        matrix = None
    try:
        if original_parent and cmds.objExists(original_parent):
            cmds.parent(driven, original_parent, a=True)
        else:
            cmds.parent(driven, w=True)
    except Exception:
        return False
    if matrix:
        try:
            cmds.xform(driven, ws=True, m=matrix)
        except Exception:
            pass
    return True


def CPF_restore_follower_driven_parent(follower):
    if not follower or not cmds.objExists(follower):
        return False
    try:
        driven = cmds.getAttr(follower + ".cpfFollowDrivenObject") if cmds.objExists(follower + ".cpfFollowDrivenObject") else ""
    except Exception:
        driven = ""
    try:
        original_parent = cmds.getAttr(follower + ".cpfFollowOriginalParent") if cmds.objExists(follower + ".cpfFollowOriginalParent") else ""
    except Exception:
        original_parent = ""
    return CPF_restore_driven_parent_from_locator(driven, follower, original_parent)


def CPF_mesh_follower_target_position(follower):
    drive_group = CPF_mesh_follower_drive_group(follower)
    if drive_group:
        try:
            value = cmds.xform(drive_group, q=True, ws=True, t=True)
            return (float(value[0]), float(value[1]), float(value[2]))
        except Exception:
            pass
    pair_blend = CPF_mesh_follower_pair_blend(follower)
    if pair_blend:
        try:
            value = cmds.getAttr(pair_blend + ".inTranslate2")[0]
            return (float(value[0]), float(value[1]), float(value[2]))
        except Exception:
            pass
    try:
        value = cmds.xform(follower, q=True, ws=True, t=True)
        return (float(value[0]), float(value[1]), float(value[2]))
    except Exception:
        return (0.0, 0.0, 0.0)


def CPF_mesh_follower_target_rotation(follower):
    drive_group = CPF_mesh_follower_drive_group(follower)
    if drive_group:
        try:
            value = cmds.xform(drive_group, q=True, ws=True, ro=True)
            return (float(value[0]), float(value[1]), float(value[2]))
        except Exception:
            pass
    pair_blend = CPF_mesh_follower_pair_blend(follower)
    if pair_blend:
        values = []
        for attr in ("inRotateX2", "inRotateY2", "inRotateZ2"):
            try:
                values.append(float(cmds.getAttr(pair_blend + "." + attr)))
            except Exception:
                values.append(0.0)
        return tuple(values)
    try:
        value = cmds.xform(follower, q=True, ws=True, ro=True)
        return (float(value[0]), float(value[1]), float(value[2]))
    except Exception:
        return (0.0, 0.0, 0.0)


def CPF_mesh_follower_rest_rotation(follower):
    pair_blend = CPF_mesh_follower_pair_blend(follower)
    if pair_blend:
        values = []
        for attr in ("inRotateX1", "inRotateY1", "inRotateZ1"):
            try:
                values.append(float(cmds.getAttr(pair_blend + "." + attr)))
            except Exception:
                values.append(0.0)
        return tuple(values)
    try:
        if cmds.objExists(follower + ".cpfFollowRestRotation"):
            value = CPF_get_double3_attr(follower, "cpfFollowRestRotation")
            return (float(value[0]), float(value[1]), float(value[2]))
    except Exception:
        pass
    return CPF_mesh_follower_target_rotation(follower)


def CPF_mesh_follower_rotate_strength(follower):
    try:
        if cmds.objExists(follower + ".cpfFollowRotate"):
            return max(0.0, min(1.0, float(cmds.getAttr(follower + ".cpfFollowRotate"))))
    except Exception:
        pass
    return 1.0


def CPF_rebuild_mesh_follower_offset_constraint(follower, locator_t=None, locator_r=None):
    try:
        cmds.dgeval(follower + ".worldMatrix[0]")
    except Exception:
        pass
    return CPF_mesh_follower_pair_blend(follower)


def CPF_refresh_mesh_follower_node(follower):
    node = CPF_mesh_follower_node(follower)
    slot = CPF_mesh_follower_slot(follower)
    mesh = CPF_follower_mesh(follower)
    if not node or slot is None or not mesh:
        return False
    try:
        target_t = CPF_mesh_follower_target_position(follower)
        target_r = CPF_mesh_follower_target_rotation(follower)
        rest_r = CPF_mesh_follower_rest_rotation(follower)
        zero = (0.0, 0.0, 0.0)
        index = int(cmds.getAttr(follower + ".cpfFollowVertex"))
        radius = float(cmds.getAttr(follower + ".cpfFollowRadius"))
        points = CPF_mesh_points(mesh, om.MSpace.kWorld)
        if CPF_follower_mode(follower) == "radiusVertex":
            distances = CPF_get_radius_vertex_rest_distances(follower)
            if not distances:
                distances = CPF_radius_vertex_rest_distances(points, index)
                CPF_store_radius_vertex_rest_distances(follower, distances)
            ids, weights = CPF_follower_vertex_weights_from_distances(index, radius, distances)
        else:
            ids, weights = CPF_follower_vertex_weights(mesh, index, radius, points=points)
        center = CPF_weighted_center_from_ids(points, ids, weights)
        offset = (
            float(target_t[0]) - float(center[0]),
            float(target_t[1]) - float(center[1]),
            float(target_t[2]) - float(center[2]),
        )
        rest_vectors = CPF_radius_vertex_rest_vectors(points, ids, weights) if CPF_follower_mode(follower) == "radiusVertex" else None
        CPF_set_mesh_follower_node_slot(
            node, slot, mesh, index, radius, target_t, offset,
            points=points, rotation_offset=zero,
            rest_rotation=tuple(math.radians(float(value)) for value in rest_r),
            ids_weights=(ids, weights),
            rest_vectors=rest_vectors,
        )
        CPF_mesh_follower_sync_rotation_offset(node, slot, target_r)
        CPF_rebuild_mesh_follower_offset_constraint(follower)
        return True
    except Exception as exc:
        print("Mesh follower node refresh skipped:", follower, exc)
    return False


def CPF_remove_mesh_follower_backend_slot(node, slot):
    if not node or slot is None:
        return
    for attr in (
        "followerIndices", "followerWeights", "followerRestVectors", "followerOffset", "followerRestPosition",
        "followerRotationOffset", "followerRestRotation",
        "followerRotationStrength", "followerStrength",
        "outputTranslateX", "outputTranslateY", "outputTranslateZ",
        "outputRotateX", "outputRotateY", "outputRotateZ",
    ):
        plug = "%s.%s[%d]" % (node, attr, slot)
        try:
            for src in cmds.listConnections(plug, s=True, d=False, p=True) or []:
                try:
                    cmds.disconnectAttr(src, plug)
                except Exception:
                    pass
            for dst in cmds.listConnections(plug, s=False, d=True, p=True) or []:
                try:
                    cmds.disconnectAttr(plug, dst)
                except Exception:
                    pass
            cmds.removeMultiInstance(plug, b=True)
        except Exception:
            pass


def CPF_remove_mesh_follower_node_slot(follower):
    CPF_remove_mesh_follower_backend_slot(CPF_mesh_follower_node(follower), CPF_mesh_follower_slot(follower))


def CPF_update_mesh_followers(followers=None, refresh_rivet=False, *a):
    followers = followers or CPF_all_mesh_followers()
    followers = [CPF_long(f) for f in followers if f and cmds.objExists(f) and CPF_is_mesh_follower(f)]
    if not followers:
        return 0

    by_mesh = {}
    for follower in followers:
        mesh = CPF_follower_mesh(follower)
        if mesh:
            by_mesh.setdefault(mesh, []).append(follower)

    updated = 0
    for mesh, mesh_followers in by_mesh.items():
        if not mesh or not cmds.objExists(mesh):
            continue
        try:
            CPF_eval_mesh(mesh)
        except Exception:
            pass
        try:
            points = CPF_mesh_points(mesh, om.MSpace.kWorld)
        except Exception:
            points = []
        if not points:
            continue

        for follower in mesh_followers:
            if CPF_follower_mode(follower) in ("multiVertexNode", "radiusVertex"):
                if refresh_rivet and CPF_refresh_mesh_follower_node(follower):
                    updated += 1
                continue
            if CPF_follower_mode(follower) in ("rivet", "nearestRivet"):
                if refresh_rivet and CPF_refresh_mesh_follower_rivet(follower):
                    updated += 1
                continue
            try:
                index = int(cmds.getAttr(follower + ".cpfFollowVertex"))
                radius = float(cmds.getAttr(follower + ".cpfFollowRadius"))
                strength = float(cmds.getAttr(follower + ".cpfFollowStrength"))
                strength = max(0.0, min(1.0, strength))
                rest = CPF_get_double3_attr(follower, "cpfFollowRestPosition")
                offset = CPF_get_double3_attr(follower, "cpfFollowOffset")
                center = CPF_weighted_follower_center(points, index, radius)
                target = (center[0] + offset[0], center[1] + offset[1], center[2] + offset[2])
                final = (
                    rest[0] + ((target[0] - rest[0]) * strength),
                    rest[1] + ((target[1] - rest[1]) * strength),
                    rest[2] + ((target[2] - rest[2]) * strength),
                )
                cmds.xform(follower, ws=True, t=final)
                updated += 1
            except Exception as exc:
                print("Mesh follower update skipped:", follower, exc)
    return updated


def CPF_flush_mesh_follower_update():
    global CPF_FOLLOW_UPDATE_SCHEDULED
    CPF_FOLLOW_UPDATE_SCHEDULED = False
    CPF_update_mesh_followers()


def CPF_schedule_mesh_follower_update(*a):
    global CPF_FOLLOW_UPDATE_SCHEDULED
    if CPF_FOLLOW_UPDATE_SCHEDULED:
        return
    CPF_FOLLOW_UPDATE_SCHEDULED = True
    try:
        cmds.evalDeferred(CPF_flush_mesh_follower_update, lp=True)
    except Exception:
        CPF_flush_mesh_follower_update()


def CPF_install_mesh_follower_update_job():
    global CPF_FOLLOW_UPDATE_JOB
    try:
        if CPF_FOLLOW_UPDATE_JOB and cmds.scriptJob(exists=CPF_FOLLOW_UPDATE_JOB):
            return
    except Exception:
        pass
    try:
        CPF_FOLLOW_UPDATE_JOB = cmds.scriptJob(
            event=["timeChanged", CPF_schedule_mesh_follower_update],
            killWithScene=True,
            compressUndo=True,
        )
    except Exception:
        CPF_FOLLOW_UPDATE_JOB = None


def CPF_install_mesh_follower_mesh_callback(mesh):
    mesh = CPF_long(mesh) if mesh and cmds.objExists(mesh) else None
    shape = CPF_mesh_shape(mesh) if mesh else None
    for watched in (mesh, shape):
        if not watched or not cmds.objExists(watched):
            continue
        watched = CPF_long(watched)
        if CPF_FOLLOW_MESH_CALLBACKS.get(watched):
            continue

        def _mesh_dirty(node, plug, client_data, watched_node=watched):
            CPF_schedule_mesh_follower_update()

        try:
            sel = om.MSelectionList()
            sel.add(watched)
            callback_id = om.MNodeMessage.addNodeDirtyPlugCallback(sel.getDependNode(0), _mesh_dirty)
            CPF_FOLLOW_MESH_CALLBACKS[watched] = callback_id
        except Exception:
            pass


def CPF_install_mesh_follower_jobs(follower):
    follower = CPF_long(follower)
    if not follower or not cmds.objExists(follower) or not CPF_is_mesh_follower(follower):
        return
    follower_mode = CPF_follower_mode(follower)
    needs_python_update = follower_mode not in ("rivet", "multiVertexNode")
    if needs_python_update:
        CPF_install_mesh_follower_update_job()
    mesh = CPF_follower_mesh(follower)
    if mesh and needs_python_update:
        CPF_install_mesh_follower_mesh_callback(mesh)

    if not CPF_FOLLOW_DELETE_JOBS.get(follower):
        rig_nodes = CPF_follower_rig_nodes(follower)
        backend_node = CPF_mesh_follower_node(follower)
        backend_slot = CPF_mesh_follower_slot(follower)
        try:
            stored_driven = cmds.getAttr(follower + ".cpfFollowDrivenObject") if cmds.objExists(follower + ".cpfFollowDrivenObject") else ""
        except Exception:
            stored_driven = ""
        try:
            stored_original_parent = cmds.getAttr(follower + ".cpfFollowOriginalParent") if cmds.objExists(follower + ".cpfFollowOriginalParent") else ""
        except Exception:
            stored_original_parent = ""

        def _deleted_follower(
            follower_name=follower,
            stored_backend=backend_node,
            stored_slot=backend_slot,
            driven_node=stored_driven,
            original_parent=stored_original_parent,
        ):
            try:
                CPF_restore_driven_parent_from_locator(driven_node, follower_name, original_parent)
            except Exception:
                pass
            try:
                CPF_remove_mesh_follower_backend_slot(stored_backend, stored_slot)
            except Exception:
                pass
            CPF_FOLLOW_DELETE_JOBS.pop(follower_name, None)
            CPF_FOLLOW_ATTR_JOBS.pop(follower_name, None)
            for node in rig_nodes:
                if node and cmds.objExists(node):
                    try:
                        cmds.delete(node)
                    except Exception:
                        pass
            CPF_schedule_mesh_follower_update()

        try:
            CPF_FOLLOW_DELETE_JOBS[follower] = cmds.scriptJob(
                nodeDeleted=[follower, _deleted_follower],
                killWithScene=True,
                compressUndo=True,
            )
        except Exception:
            pass

    if follower not in CPF_FOLLOW_ATTR_JOBS:
        jobs = []
        for attr in ("cpfFollowRadius", "cpfFollowStrength", "cpfFollowVertex"):
            if not cmds.objExists(follower + "." + attr):
                continue
            def _follower_attr_changed(follower_name=follower, changed_attr=attr):
                if not cmds.objExists(follower_name):
                    return
                mode = CPF_follower_mode(follower_name)
                if mode == "rivet":
                    if changed_attr in ("cpfFollowRadius", "cpfFollowVertex"):
                        CPF_refresh_mesh_follower_rivet(follower_name)
                elif mode in ("multiVertexNode", "radiusVertex"):
                    if changed_attr in ("cpfFollowRadius", "cpfFollowVertex"):
                        CPF_refresh_mesh_follower_node(follower_name)
                else:
                    CPF_schedule_mesh_follower_update()

            try:
                jobs.append(cmds.scriptJob(
                    attributeChange=[follower + "." + attr, _follower_attr_changed],
                    killWithScene=True,
                    compressUndo=True,
                ))
            except Exception:
                pass
        CPF_FOLLOW_ATTR_JOBS[follower] = jobs


def CPF_install_existing_mesh_follower_jobs():
    for follower in CPF_all_mesh_followers():
        CPF_install_mesh_follower_jobs(follower)
    CPF_cleanup_mesh_followers()


def CPF_cleanup_mesh_followers(*a):
    for follower in list(CPF_FOLLOW_DELETE_JOBS):
        if cmds.objExists(follower):
            continue
        CPF_FOLLOW_DELETE_JOBS.pop(follower, None)
        CPF_FOLLOW_ATTR_JOBS.pop(follower, None)

    helper_types = ("transform", "follicle", "pointConstraint", "orientConstraint", "parentConstraint", "reverse", "pairBlend")
    for node_type in helper_types:
        for node in cmds.ls(type=node_type, l=True) or []:
            try:
                if not (cmds.objExists(node + ".cpfMeshFollowerHelper") and cmds.getAttr(node + ".cpfMeshFollowerHelper")):
                    continue
                owner_connections = []
                try:
                    owner_connections = cmds.listConnections(node + ".cpfFollowerOwnerMessage", s=True, d=False) or []
                except Exception:
                    owner_connections = []
                if any(owner and cmds.objExists(owner) for owner in owner_connections):
                    continue
                owner = cmds.getAttr(node + ".cpfFollowerOwner") if cmds.objExists(node + ".cpfFollowerOwner") else None
                if owner and cmds.objExists(owner):
                    continue
                cmds.delete(node)
            except Exception:
                pass

    active_watch_nodes = set()
    for follower in CPF_all_mesh_followers():
        mesh = CPF_follower_mesh(follower)
        shape = CPF_mesh_shape(mesh) if mesh else None
        for watched in (mesh, shape):
            if watched and cmds.objExists(watched):
                active_watch_nodes.add(CPF_long(watched))

    for watched, callback_id in list(CPF_FOLLOW_MESH_CALLBACKS.items()):
        if watched and cmds.objExists(watched) and CPF_long(watched) in active_watch_nodes:
            continue
        try:
            om.MMessage.removeCallback(callback_id)
        except Exception:
            pass
        CPF_FOLLOW_MESH_CALLBACKS.pop(watched, None)

    for node in CPF_all_mesh_follower_backends():
        try:
            indices = cmds.getAttr(node + ".followerIndices", multiIndices=True) or []
        except Exception:
            indices = []
        if indices:
            continue
        try:
            cmds.delete(node)
        except Exception:
            pass


def CPF_create_mesh_followers_from_selection(*a):
    ordered_selection = cmds.ls(os=True, l=True) or []
    plain_selection = cmds.ls(sl=True, l=True) or []
    selection = ordered_selection if len(ordered_selection) >= len(plain_selection) else plain_selection
    if len(selection) < 2:
        raise RuntimeError("Select one or more joints/controls and one polygon mesh.")

    mesh = None
    mesh_item = None
    for item in reversed(selection):
        candidate = CPF_mesh_transform_from_item(item)
        if candidate:
            mesh = CPF_long(candidate)
            mesh_item = item
            break
    if not mesh:
        raise RuntimeError("Select one polygon mesh with the joints/controls.")

    objects = []
    for item in selection:
        if item == mesh_item:
            continue
        obj = CPF_dag_transform_from_item(item)
        if not obj or obj == mesh or "." in item:
            continue
        objects.append(obj)
    objects = list(dict.fromkeys(objects))
    objects.sort(key=CPF_dag_depth, reverse=True)
    if not objects:
        raise RuntimeError("Select at least one joint/control with the mesh.")

    points = CPF_mesh_points(mesh, om.MSpace.kWorld)
    if not points:
        raise RuntimeError("Selected mesh has no readable vertices.")

    made = []
    cmds.undoInfo(openChunk=True)
    try:
        for obj in objects:
            try:
                rest = cmds.xform(obj, q=True, ws=True, t=True)
            except Exception:
                rest = cmds.xform(obj, q=True, ws=True, rp=True)
            index = CPF_nearest_vertex_index(mesh, rest)
            locator = CPF_create_mesh_follower_radius_vertex(mesh, obj, index, rest, points)
            made.append(CPF_long(locator))
    finally:
        cmds.undoInfo(closeChunk=True)

    if made:
        cmds.select(made, r=True)
    print("Created %d mesh follower locator(s) on %s." % (len(made), CPF_short(mesh)))
    return made


def CPF_update_selected_mesh_followers(*a):
    followers = CPF_selected_mesh_followers() or CPF_all_mesh_followers()
    updated = CPF_update_mesh_followers(followers, refresh_rivet=True)
    print("Updated %d mesh follower attachment(s)." % updated)
    return updated


def CPF_delete_selected_mesh_followers(*a):
    followers = CPF_selected_mesh_followers()
    if not followers:
        raise RuntimeError("Select one or more Cloak Sim mesh follower locators.")
    deleted = 0
    cmds.undoInfo(openChunk=True)
    try:
        for follower in followers:
            rig_nodes = CPF_follower_rig_nodes(follower)
            try:
                CPF_restore_follower_driven_parent(follower)
            except Exception:
                pass
            try:
                if CPF_follower_mode(follower) in ("multiVertexNode", "radiusVertex"):
                    CPF_remove_mesh_follower_node_slot(follower)
            except Exception:
                pass
            try:
                if cmds.objExists(follower):
                    cmds.delete(follower)
                    deleted += 1
            except Exception:
                pass
            for node in rig_nodes:
                if node and cmds.objExists(node):
                    try:
                        cmds.delete(node)
                    except Exception:
                        pass
    finally:
        cmds.undoInfo(closeChunk=True)
    CPF_cleanup_mesh_followers()
    print("Deleted %d mesh follower locator(s)." % deleted)
    return deleted


def CPF_create_settings_mesh(*a):
    if not CPF_DATA.get("groups"):
        CPF_load_phys()
    obj = cmds.polyCube(w=1, h=1, d=1, n=CPF_TAG + "_SETTINGS")[0]
    cmds.addAttr(obj, ln="cpfCurvePhysicSettings", at="bool")
    cmds.setAttr(obj + ".cpfCurvePhysicSettings", 1)
    cmds.addAttr(obj, ln="cpfPointData", dt="string")
    data = []
    for sh, d in CPF_DATA.get("groups", {}).items():
        data.append({
            "sh": sh,
            "tr": d.get("tr"),
            "mode": "Mesh",
            "ids": sorted(d.get("ids", [])),
            "profile": d.get("profile", "surface"),
        })
    cmds.setAttr(obj + ".cpfPointData", json.dumps(data), type="string")
    cmds.select(obj, r=True)
    return obj


def CPF_settings_meshes_from_selection():
    out = []
    for o in cmds.ls(sl=True, l=True) or []:
        if cmds.objExists(o + ".cpfCurvePhysicSettings") and cmds.getAttr(o + ".cpfCurvePhysicSettings"):
            out.append(o)
    return out


def CPF_groups_from_settings(mesh):
    groups = {}
    try:
        data = json.loads(cmds.getAttr(mesh + ".cpfPointData") or "[]")
    except Exception:
        data = []
    for item in data:
        tr = item.get("tr")
        sh = CPF_mesh_shape(tr) if tr and cmds.objExists(tr) else item.get("sh")
        if sh and tr and cmds.objExists(sh) and cmds.objExists(tr):
            ids = sorted(set(item.get("ids", [])))
            profile = item.get("profile") if item.get("profile") in CPF_PROFILE_DEFAULTS else CPF_selection_profile(tr, ids)
            groups[sh] = {"tr": tr, "mode": "Mesh", "ids": ids, "profile": profile}
    return groups


def CPF_unique_name(base):
    if not cmds.objExists(base):
        return base
    i = 1
    while True:
        name = "%s_%02d" % (base, i)
        if not cmds.objExists(name):
            return name
        i += 1


def CPF_make_add_layer():
    name = CPF_unique_name(CPF_ADD_LAYER)
    try:
        layer = cmds.animLayer(name, override=False)
    except Exception:
        try:
            layer = cmds.animLayer(n=name, override=False)
        except Exception:
            return None
    try:
        cmds.setAttr(layer + ".override", 0)
    except Exception:
        pass
    try:
        cmds.animLayer(layer, e=True, selected=True, preferred=True)
    except Exception:
        pass
    return layer


def CPF_add_attr_layer(layer, attr):
    if not layer:
        return
    try:
        cmds.animLayer(layer, e=True, attribute=attr)
    except Exception:
        try:
            cmds.animLayer(layer, e=True, addAttribute=attr)
        except Exception:
            pass


def CPF_world_to_local(mesh, point):
    try:
        matrix = om.MMatrix(cmds.xform(mesh, q=True, ws=True, m=True))
        p = om.MPoint(point[0], point[1], point[2]) * matrix.inverse()
        return (p.x, p.y, p.z)
    except Exception:
        return tuple(point)


def CPF_vtx_attr(shape, index, axis):
    return "%s.pnts[%d].%s" % (shape, int(index), axis)


def CPF_mesh_points(mesh, space=om.MSpace.kObject):
    shape = CPF_mesh_shape(mesh)
    if not shape:
        return []
    sel = om.MSelectionList()
    sel.add(shape)
    dag = sel.getDagPath(0)
    points = om.MFnMesh(dag).getPoints(space)
    return [(p.x, p.y, p.z) for p in points]


def CPF_eval_mesh(mesh):
    shape = CPF_mesh_shape(mesh)
    if not shape:
        return
    try:
        cmds.dgeval(shape + ".worldMesh[0]")
    except Exception:
        cmds.refresh(f=True)


def CPF_deformer_mesh(node):
    try:
        geoms = cmds.deformer(node, q=True, geometry=True) or []
    except Exception:
        geoms = []
    for geom in geoms:
        mesh = CPF_geometry_transform_from_item(geom)
        if mesh:
            return mesh
    try:
        shape = cmds.listConnections(node + ".outputGeometry", s=False, d=True, shapes=True) or []
        for item in shape:
            mesh = CPF_geometry_transform_from_item(item)
            if mesh:
                return mesh
    except Exception:
        pass
    return None


def CPF_history_deformers(mesh):
    if not mesh or not cmds.objExists(mesh):
        return []
    history = cmds.listHistory(mesh, pruneDagObjects=True) or []
    return [n for n in history if cmds.objExists(n) and cmds.nodeType(n) == "cloakSimV2Deformer"]


def CPF_selected_deformer_nodes(allow_multiple=False):
    nodes = []
    for item in cmds.ls(sl=True, l=True) or []:
        bare = item.split(".", 1)[0]
        if cmds.objExists(bare) and CPF_is_input(bare):
            node = CPF_input_deformer(bare)
            if node:
                nodes.append(node)
            continue
        if cmds.objExists(bare) and cmds.nodeType(bare) == "cloakSimV2Deformer":
            nodes.append(bare)
            continue
        geo = CPF_geometry_transform_from_item(item)
        if geo:
            nodes.extend(CPF_history_deformers(geo))
    nodes = list(dict.fromkeys(nodes))
    if not nodes:
        nodes = [n for n in CPF_DATA.get("deformers", []) if cmds.objExists(n)]
    if not allow_multiple and len(nodes) > 1:
        cmds.select(nodes, r=True)
        raise RuntimeError("Multiple physics inputs found. Select one cloakSimV2Deformer node.")
    return nodes


def CPF_selected_inputs_or_deformers(allow_multiple=False):
    inputs = CPF_selected_input_nodes()
    if inputs:
        if not allow_multiple and len(inputs) > 1:
            cmds.select(inputs, r=True)
            raise RuntimeError("Multiple physics inputs selected. Select one input object.")
        return inputs, [CPF_input_deformer(i) for i in inputs if CPF_input_deformer(i)]
    nodes = CPF_selected_deformer_nodes(allow_multiple=allow_multiple)
    return [], nodes


def CPF_selected_physics_nodes_strict():
    nodes = []
    for item in cmds.ls(sl=True, l=True) or []:
        bare = item.split(".", 1)[0]
        if cmds.objExists(bare) and CPF_is_input(bare):
            node = CPF_input_deformer(bare)
            if node:
                nodes.append(node)
            continue
        if cmds.objExists(bare) and cmds.nodeType(bare) == "cloakSimV2Deformer":
            nodes.append(bare)
            continue
        geo = CPF_geometry_transform_from_item(item)
        if geo:
            nodes.extend(CPF_history_deformers(geo))
    return [n for n in dict.fromkeys(nodes) if n and cmds.objExists(n)]


def CPF_input_for_deformer(node):
    try:
        con = cmds.listConnections(node + ".cpfInputControllerMessage", s=True, d=False, type="transform") or []
        for item in con:
            if CPF_is_input(item):
                return item
    except Exception:
        pass
    for item in cmds.ls(type="transform", l=True) or []:
        if CPF_is_input(item) and CPF_input_deformer(item) == node:
            return item
    return None


def CPF_dynamic_ids(node, mesh):
    count = CPF_geometry_point_count(mesh)
    ids = []
    for index in range(count):
        try:
            value = cmds.getAttr("%s.weightList[0].weights[%d]" % (node, index))
        except Exception:
            value = 1.0
        if value is None or float(value) > 1.0e-5:
            ids.append(index)
    return ids if ids else list(range(count))


def CPF_driven_or_self_plug(node, attr):
    plug = node + "." + attr
    try:
        sources = cmds.listConnections(plug, s=True, d=False, p=True) or []
    except Exception:
        sources = []
    return sources[0] if sources else plug


def CPF_set_plug(plug, value):
    try:
        cmds.setAttr(plug, lock=False)
    except Exception:
        pass
    cmds.setAttr(plug, value)


def CPF_bake_deformer_to_layer(node, layer, start, end, ids=None, envelope_plug=None):
    mesh = CPF_deformer_mesh(node)
    shape = CPF_mesh_shape(mesh) if mesh else None
    if not mesh or not shape:
        return 0

    ids = sorted(set(int(i) for i in (ids if ids is not None else CPF_dynamic_ids(node, mesh))))
    frames = list(range(int(start), int(end) + 1))
    envelope_plug = envelope_plug or CPF_driven_or_self_plug(node, "envelope")
    original_envelope = cmds.getAttr(envelope_plug)
    samples = {}

    for frame in frames:
        cmds.currentTime(frame, e=True)
        CPF_set_plug(envelope_plug, original_envelope)
        cmds.dgdirty(node)
        CPF_eval_mesh(mesh)
        sim_points = CPF_mesh_points(mesh)

        CPF_set_plug(envelope_plug, 0.0)
        cmds.dgdirty(node)
        CPF_eval_mesh(mesh)
        base_points = CPF_mesh_points(mesh)

        frame_values = {}
        for i in ids:
            if i >= len(sim_points) or i >= len(base_points):
                continue
            frame_values[i] = (
                sim_points[i][0] - base_points[i][0],
                sim_points[i][1] - base_points[i][1],
                sim_points[i][2] - base_points[i][2],
            )
        samples[frame] = frame_values

    CPF_set_plug(envelope_plug, 0.0)
    attrs = []
    for i in ids:
        attrs.extend(CPF_vtx_attr(shape, i, a) for a in ("pntx", "pnty", "pntz"))
    try:
        cmds.cutKey(attrs, t=(start, end), clear=True)
    except Exception:
        pass

    for attr in attrs:
        try:
            cmds.setAttr(attr, lock=False)
        except Exception:
            pass
        CPF_add_attr_layer(layer, attr)

    for frame in frames:
        for i, values in samples[frame].items():
            for axis, value in zip(("pntx", "pnty", "pntz"), values):
                attr = CPF_vtx_attr(shape, i, axis)
                try:
                    if layer:
                        cmds.setKeyframe(attr, t=(frame,), v=value, animLayer=layer, insertBlend=True)
                    else:
                        cmds.setKeyframe(attr, t=(frame,), v=value)
                except Exception:
                    cmds.setKeyframe(attr, t=(frame,), v=value)
    try:
        CPF_set_plug(envelope_plug, 0.0)
    except Exception:
        pass
    return len(ids)


def CPF_input_envelope_plug(ctrl, node):
    if ctrl and CPF_attr_exists(ctrl, "envelope"):
        return ctrl + ".envelope"
    return CPF_driven_or_self_plug(node, "envelope")


def CPF_input_job(ctrl):
    node = CPF_input_deformer(ctrl)
    if not node or not cmds.objExists(node):
        return None
    return {
        "node": node,
        "ctrl": ctrl,
        "mesh": CPF_deformer_mesh(node),
        "ids": CPF_input_ids(ctrl),
        "envelope": CPF_input_envelope_plug(ctrl, node),
    }


def CPF_expand_overlapping_inputs(inputs):
    selected = list(dict.fromkeys(inputs))
    selected_set = set(selected)
    queue = list(selected)
    all_inputs = CPF_all_input_nodes()

    while queue:
        ctrl = queue.pop(0)
        mesh = CPF_input_mesh(ctrl)
        ids = set(CPF_input_ids(ctrl))
        if not mesh or not ids:
            continue
        for other in all_inputs:
            if other in selected_set or CPF_input_mesh(other) != mesh:
                continue
            try:
                if CPF_attr_exists(other, "envelope") and float(cmds.getAttr(other + ".envelope")) <= 1.0e-5:
                    continue
            except Exception:
                pass
            other_ids = set(CPF_input_ids(other))
            if ids.intersection(other_ids):
                selected.append(other)
                selected_set.add(other)
                queue.append(other)
    return selected


def CPF_bake_deformer_group_to_layer(jobs, layer, start, end):
    jobs = [j for j in jobs if j and j.get("node") and cmds.objExists(j.get("node"))]
    if not jobs:
        return 0

    mesh = jobs[0].get("mesh") or CPF_deformer_mesh(jobs[0]["node"])
    shape = CPF_mesh_shape(mesh) if mesh else None
    if not mesh or not shape:
        return 0

    ids = set()
    for job in jobs:
        job_ids = job.get("ids")
        if job_ids is None:
            job_ids = CPF_dynamic_ids(job["node"], mesh)
        ids.update(int(i) for i in job_ids)
    ids = sorted(ids)
    if not ids:
        return 0

    frames = list(range(int(start), int(end) + 1))
    envelope_values = {}
    for job in jobs:
        plug = job.get("envelope") or CPF_driven_or_self_plug(job["node"], "envelope")
        if plug not in envelope_values:
            envelope_values[plug] = cmds.getAttr(plug)

    samples = {}
    for frame in frames:
        cmds.currentTime(frame, e=True)
        for plug, value in envelope_values.items():
            CPF_set_plug(plug, value)
        for job in jobs:
            cmds.dgdirty(job["node"])
        CPF_eval_mesh(mesh)
        sim_points = CPF_mesh_points(mesh)

        for plug in envelope_values:
            CPF_set_plug(plug, 0.0)
        for job in jobs:
            cmds.dgdirty(job["node"])
        CPF_eval_mesh(mesh)
        base_points = CPF_mesh_points(mesh)

        frame_values = {}
        for i in ids:
            if i >= len(sim_points) or i >= len(base_points):
                continue
            frame_values[i] = (
                sim_points[i][0] - base_points[i][0],
                sim_points[i][1] - base_points[i][1],
                sim_points[i][2] - base_points[i][2],
            )
        samples[frame] = frame_values

    for plug in envelope_values:
        CPF_set_plug(plug, 0.0)

    attrs = []
    for i in ids:
        attrs.extend(CPF_vtx_attr(shape, i, a) for a in ("pntx", "pnty", "pntz"))
    try:
        cmds.cutKey(attrs, t=(start, end), clear=True)
    except Exception:
        pass

    for attr in attrs:
        try:
            cmds.setAttr(attr, lock=False)
        except Exception:
            pass
        CPF_add_attr_layer(layer, attr)

    for frame in frames:
        for i, values in samples[frame].items():
            for axis, value in zip(("pntx", "pnty", "pntz"), values):
                attr = CPF_vtx_attr(shape, i, axis)
                try:
                    if layer:
                        cmds.setKeyframe(attr, t=(frame,), v=value, animLayer=layer, insertBlend=True)
                    else:
                        cmds.setKeyframe(attr, t=(frame,), v=value)
                except Exception:
                    cmds.setKeyframe(attr, t=(frame,), v=value)
    return len(ids)


def CPF_apply(*a):
    inputs = CPF_selected_input_nodes()
    jobs = []
    if inputs:
        for ctrl in CPF_expand_overlapping_inputs(inputs):
            job = CPF_input_job(ctrl)
            if job:
                jobs.append(job)
    else:
        _, nodes = CPF_selected_inputs_or_deformers(allow_multiple=True)
        if not nodes:
            nodes = cmds.ls(sl=True, type="cloakSimV2Deformer") or CPF_DATA.get("deformers", [])
        for node in [n for n in nodes if cmds.objExists(n)]:
            ctrl = CPF_input_for_deformer(node)
            ids = CPF_input_ids(ctrl) if ctrl else None
            jobs.append({
                "node": node,
                "ctrl": ctrl,
                "mesh": CPF_deformer_mesh(node),
                "ids": ids,
                "envelope": CPF_input_envelope_plug(ctrl, node),
            })

    if not jobs:
        raise RuntimeError("Select a physics input object or cloakSimV2Deformer node.")

    start = cmds.playbackOptions(q=True, minTime=True)
    end = cmds.playbackOptions(q=True, maxTime=True)
    layer = CPF_make_add_layer()
    baked_points = 0
    current_time = cmds.currentTime(q=True)
    cmds.undoInfo(openChunk=True)
    try:
        jobs_by_mesh = {}
        for job in jobs:
            mesh = job.get("mesh")
            if mesh:
                jobs_by_mesh.setdefault(mesh, []).append(job)
        for mesh_jobs in jobs_by_mesh.values():
            baked_points += CPF_bake_deformer_group_to_layer(mesh_jobs, layer, start, end)
        cmds.refresh(f=True)
    finally:
        try:
            cmds.currentTime(current_time, e=True)
        except Exception:
            pass
        cmds.undoInfo(closeChunk=True)

    print("Applied realtime mesh physics to animLayer %s: %d points, frames %s-%s. Envelope set to 0." % (
        layer or "<base>",
        baked_points,
        int(start),
        int(end),
    ))


def CPF_delete_input(*a):
    inputs, nodes = CPF_selected_inputs_or_deformers(allow_multiple=False)
    if not nodes:
        raise RuntimeError("Select a physics input object or a mesh with one physics input.")
    node = nodes[0]
    ctrl = inputs[0] if inputs else CPF_input_for_deformer(node)
    try:
        cmds.delete(node)
        if ctrl and cmds.objExists(ctrl):
            cmds.delete(ctrl)
    finally:
        CPF_forget_deformer(node)
        CPF_update()


def CPF_run(*a):
    input_nodes = CPF_selected_input_nodes()
    if input_nodes:
        groups = CPF_input_groups(input_nodes)
        if not groups:
            raise RuntimeError("Selected input object has no stored vertices.")
        CPF_DATA["groups"] = groups
        CPF_select_loaded()
        CPF_update()
        return

    selected_passives = CPF_selected_passive_nodes()
    selected_winds = CPF_selected_wind_nodes()
    CPF_load_plugin()

    settings = CPF_settings_meshes_from_selection()
    if settings:
        groups = {}
        for s in settings:
            groups.update(CPF_groups_from_settings(s))
        if groups:
            CPF_DATA["groups"] = groups
    else:
        CPF_load_phys()

    made = []
    controllers = []
    cmds.undoInfo(openChunk=True)
    try:
        for shape, d in CPF_DATA.get("groups", {}).items():
            mesh = d.get("tr")
            mode = d.get("mode", CPF_geometry_mode(mesh))
            ids = d.get("ids", [])
            if not mesh or not cmds.objExists(mesh) or not ids:
                continue
            cmds.select(mesh, r=True)
            node = cmds.deformer(mesh, type="cloakSimV2Deformer", name=CPF_TAG + "_def#")[0]
            try:
                cmds.connectAttr("time1.outTime", node + ".time", f=True)
            except Exception:
                pass
            CPF_configure_deformer(node)
            CPF_apply_weights(node, mesh, ids, mode)
            CPF_connect_pins(node, shape)
            CPF_connect_passives(node, selected_passives if selected_passives else None)
            CPF_connect_winds(node, selected_winds if selected_winds else None)
            ctrl = CPF_create_input_controller(mesh, shape, ids, node, d.get("profile", "surface"), mode)
            cmds.dgdirty(node)
            made.append(node)
            controllers.append(ctrl)
        cmds.refresh(f=True)
    finally:
        cmds.undoInfo(closeChunk=True)

    CPF_DATA["deformers"] = made
    if controllers:
        cmds.select(controllers, r=True)
    elif made:
        cmds.select(made, r=True)
    CPF_update()
    print("Realtime deformer nodes:", ", ".join(made) if made else "none")


def CPF_reset(*a):
    nodes = cmds.ls(sl=True, type="cloakSimV2Deformer") or CPF_DATA.get("deformers", [])
    current = cmds.currentTime(q=True)
    for node in nodes:
        if cmds.objExists(node):
            cmds.setAttr(node + ".resetTime", current)
            cmds.dgdirty(node)
            cmds.refresh(f=True)
    CPF_update()


def CPF_update(*a):
    pts, mode = CPF_loaded_count_mode()
    info = CPF_DATA.get("ui", {}).get("info")
    if info and cmds.control(info, ex=True):
        cmds.text(info, e=True, l="Loaded: %d" % pts)


def CPF_ui():
    CPF_install_existing_delete_jobs()
    CPF_install_existing_pin_delete_jobs()
    CPF_install_existing_passive_delete_jobs()
    CPF_install_existing_wind_delete_jobs()
    CPF_install_existing_mesh_follower_jobs()
    CPF_install_cleanup_job()
    CPF_cleanup_orphan_deformers()
    CPF_cleanup_orphan_passive_slots()
    CPF_cleanup_orphan_wind_slots()
    CPF_cleanup_mesh_followers()
    CPF_cleanup_orphan_pin_targets()
    CPF_reconnect_existing_pins()
    if cmds.window(CPF_WIN, ex=True):
        cmds.deleteUI(CPF_WIN)
    cmds.window(CPF_WIN, t=CPF_TOOL_NAME, wh=(444, 124), s=True)
    cmds.columnLayout(adj=True, rs=4)
    CPF_DATA["ui"]["info"] = cmds.text(l="Loaded: 0", h=24)
    cmds.rowLayout(nc=3, cw3=(144, 144, 144), ct3=("both", "both", "both"), co3=(0, 0, 0))
    pin_btn = CPF_icon_button("Pin Joint", "cloak_pin.svg", CPF_add_pin, height=34, width=144)
    pin_menu = cmds.popupMenu(parent=pin_btn, button=3)
    CPF_icon_menu_item(pin_menu, "Add Selected Joints To Physic", "cloak_add_pin.svg", CPF_add_selected_joints_to_physic)
    CPF_icon_menu_item(pin_menu, "Clean Deleted Pins And Joints", "cloak_delete.svg", CPF_cleanup_orphan_pin_targets)
    passive_btn = CPF_icon_button("Passive", "cloak_passive_sphere.svg", CPF_create_passive_sphere, height=34, width=144)
    passive_menu = cmds.popupMenu(parent=passive_btn, button=3)
    CPF_icon_menu_item(passive_menu, "Create Passive Cylinder", "cloak_passive_cylinder.svg", CPF_create_passive_cylinder)
    CPF_icon_menu_item(passive_menu, "Add Selected Passive To Selected Input", "cloak_passive_sphere.svg", CPF_add_selected_passives_to_selected_inputs)
    CPF_icon_menu_item(passive_menu, "Clean Deleted Passives", "cloak_delete.svg", CPF_cleanup_orphan_passive_slots)
    wind_btn = CPF_icon_button("Wind", "cloak_wind.svg", CPF_create_wind_light, height=34, width=144)
    wind_menu = cmds.popupMenu(parent=wind_btn, button=3)
    CPF_icon_menu_item(wind_menu, "Add Selected Wind To Selected Input", "cloak_wind.svg", CPF_add_selected_winds_to_selected_inputs)
    CPF_icon_menu_item(wind_menu, "Clean Deleted Winds", "cloak_delete.svg", CPF_cleanup_orphan_wind_slots)
    cmds.setParent("..")
    follow_btn = CPF_icon_button("Mesh Follower", "cloak_follower.svg", CPF_create_mesh_followers_from_selection, height=34)
    follow_menu = cmds.popupMenu(parent=follow_btn, button=3)
    CPF_icon_menu_item(follow_menu, "Update Selected Followers", "cloak_refresh.svg", CPF_update_selected_mesh_followers)
    CPF_icon_menu_item(follow_menu, "Clean Follower Jobs", "cloak_delete.svg", CPF_cleanup_mesh_followers)
    cmds.separator(h=6, st="in")
    CPF_icon_button("Run Physic", "cloak_run.svg", CPF_run, height=42)
    cmds.showWindow(CPF_WIN)
    CPF_update()


def CPF_main():
    CPF_ui()


CPF_main()

