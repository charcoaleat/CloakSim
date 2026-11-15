#include "cpfDynamicMeshDeformer.h"
#include "cpfMeshFollowerNode.h"

#include <maya/MFnPlugin.h>

MStatus initializePlugin(MObject obj)
{
    MStatus status;
    MFnPlugin plugin(obj, "Codex / TEST", "0.1.0", "2026");

    status = plugin.registerNode(
        cpfDynamicMeshDeformer::s_typeName,
        cpfDynamicMeshDeformer::s_id,
        cpfDynamicMeshDeformer::creator,
        cpfDynamicMeshDeformer::initialize,
        MPxNode::kDeformerNode);

    if (!status) {
        status.perror("registerNode cloakSimV2Deformer");
        return status;
    }

    status = plugin.registerNode(
        cpfMeshFollowerNode::s_typeName,
        cpfMeshFollowerNode::s_id,
        cpfMeshFollowerNode::creator,
        cpfMeshFollowerNode::initialize,
        MPxNode::kDependNode);

    if (!status) {
        status.perror("registerNode cloakSimV2FollowerNode");
        return status;
    }

    return MS::kSuccess;
}

MStatus uninitializePlugin(MObject obj)
{
    MStatus status;
    MFnPlugin plugin(obj);

    status = plugin.deregisterNode(cpfMeshFollowerNode::s_id);
    if (!status) {
        status.perror("deregisterNode cloakSimV2FollowerNode");
        return status;
    }

    status = plugin.deregisterNode(cpfDynamicMeshDeformer::s_id);
    if (!status) {
        status.perror("deregisterNode cloakSimV2Deformer");
        return status;
    }

    return MS::kSuccess;
}
