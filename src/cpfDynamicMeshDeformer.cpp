#include "cpfDynamicMeshDeformer.h"

#include <maya/MArrayDataHandle.h>
#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MDoubleArray.h>
#include <maya/MFnCompoundAttribute.h>
#include <maya/MFnDoubleArrayData.h>
#include <maya/MFnMatrixAttribute.h>
#include <maya/MFnMesh.h>
#include <maya/MFnNurbsCurve.h>
#include <maya/MFnNumericAttribute.h>
#include <maya/MFnTypedAttribute.h>
#include <maya/MFnUnitAttribute.h>
#include <maya/MGlobal.h>
#include <maya/MItGeometry.h>
#include <maya/MMatrix.h>
#include <maya/MIntArray.h>
#include <maya/MObjectArray.h>
#include <maya/MPointArray.h>
#include <maya/MPlug.h>
#include <maya/MTime.h>
#include <maya/MTimeRange.h>
#include <maya/MTransformationMatrix.h>

#include <algorithm>
#include <cmath>
#include <functional>
#include <limits>
#include <map>
#include <queue>
#include <set>

MTypeId cpfDynamicMeshDeformer::s_id(0x0012FD21);
MString cpfDynamicMeshDeformer::s_typeName("cloakSimV2Deformer");

MObject cpfDynamicMeshDeformer::s_resetTime;
MObject cpfDynamicMeshDeformer::s_time;
MObject cpfDynamicMeshDeformer::s_fps;

MObject cpfDynamicMeshDeformer::s_gravity;
MObject cpfDynamicMeshDeformer::s_damping;
MObject cpfDynamicMeshDeformer::s_minStraight;
MObject cpfDynamicMeshDeformer::s_iterations;
MObject cpfDynamicMeshDeformer::s_substeps;
MObject cpfDynamicMeshDeformer::s_collisionRadius;
MObject cpfDynamicMeshDeformer::s_groundHeight;

MObject cpfDynamicMeshDeformer::s_sphereCollider;
MObject cpfDynamicMeshDeformer::s_sphereColMatrix;
MObject cpfDynamicMeshDeformer::s_sphereColRadius;
MObject cpfDynamicMeshDeformer::s_sphereColFriction;

MObject cpfDynamicMeshDeformer::s_cylinderCollider;
MObject cpfDynamicMeshDeformer::s_cylinderColMatrix;
MObject cpfDynamicMeshDeformer::s_cylinderColFriction;

MObject cpfDynamicMeshDeformer::s_windField;
MObject cpfDynamicMeshDeformer::s_windMatrix;
MObject cpfDynamicMeshDeformer::s_windEnable;
MObject cpfDynamicMeshDeformer::s_windFactor;
MObject cpfDynamicMeshDeformer::s_windEnableTurbulence;
MObject cpfDynamicMeshDeformer::s_windTurbulenceSeed;
MObject cpfDynamicMeshDeformer::s_windTurbulenceStrength;
MObject cpfDynamicMeshDeformer::s_windTurbulenceVectorChangeScale;
MObject cpfDynamicMeshDeformer::s_windTurbulenceVectorChangeMax;

MObject cpfDynamicMeshDeformer::s_pinTarget;
MObject cpfDynamicMeshDeformer::s_pinTargetIndex;
MObject cpfDynamicMeshDeformer::s_pinTargetMatrix;
MObject cpfDynamicMeshDeformer::s_pinTargetRestMatrix;
MObject cpfDynamicMeshDeformer::s_pinTargetUseRestMatrix;
MObject cpfDynamicMeshDeformer::s_pinTargetStrength;
MObject cpfDynamicMeshDeformer::s_pinTargetSmooth;
MObject cpfDynamicMeshDeformer::s_pinTargetWeights;
MObject cpfDynamicMeshDeformer::s_simPositions;
MObject cpfDynamicMeshDeformer::s_simVelocities;

namespace
{
double clampDouble(double value, double low, double high)
{
    return std::max(low, std::min(value, high));
}

MVector safeNormal(const MVector& v, const MVector& fallback = MVector::yAxis)
{
    const double len = v.length();
    if (len < 1.0e-8) {
        return fallback;
    }
    return v / len;
}

void closestSegmentParameters(
    const MVector& p1,
    const MVector& q1,
    const MVector& p2,
    const MVector& q2,
    double& s,
    double& t)
{
    const double eps = 1.0e-8;
    const MVector d1 = q1 - p1;
    const MVector d2 = q2 - p2;
    const MVector r = p1 - p2;
    const double a = d1 * d1;
    const double e = d2 * d2;
    const double f = d2 * r;

    if (a <= eps && e <= eps) {
        s = 0.0;
        t = 0.0;
        return;
    }

    if (a <= eps) {
        s = 0.0;
        t = clampDouble(f / e, 0.0, 1.0);
        return;
    }

    const double c = d1 * r;
    if (e <= eps) {
        t = 0.0;
        s = clampDouble(-c / a, 0.0, 1.0);
        return;
    }

    const double b = d1 * d2;
    const double denom = (a * e) - (b * b);
    if (denom != 0.0) {
        s = clampDouble(((b * f) - (c * e)) / denom, 0.0, 1.0);
    } else {
        s = 0.0;
    }

    const double tNom = (b * s) + f;
    if (tNom < 0.0) {
        t = 0.0;
        s = clampDouble(-c / a, 0.0, 1.0);
    } else if (tNom > e) {
        t = 1.0;
        s = clampDouble((b - c) / a, 0.0, 1.0);
    } else {
        t = tNom / e;
    }
}

void setAffects(MObject attr)
{
    cpfDynamicMeshDeformer::attributeAffects(attr, cpfDynamicMeshDeformer::outputGeom);
}

double fractDouble(double value)
{
    return value - std::floor(value);
}

double signedNoise(double value)
{
    return (fractDouble(std::sin(value) * 43758.5453123) * 2.0) - 1.0;
}

MVector turbulenceNoise(const MVector& point, double frame, int seed, double scale)
{
    const double s = std::max(scale, 1.0e-6);
    const double px = point.x * s;
    const double py = point.y * s;
    const double pz = point.z * s;
    const double t = frame * s;
    const double base = static_cast<double>(seed) * 19.191 + t;
    return MVector(
        signedNoise(px * 12.9898 + py * 78.233 + pz * 37.719 + base),
        signedNoise(px * 39.3468 + py * 11.135 + pz * 83.155 + base + 17.17),
        signedNoise(px * 73.1562 + py * 52.235 + pz * 9.151 + base + 41.41)
    );
}

MDoubleArray encodeVectors(const std::vector<MVector>& values)
{
    MDoubleArray result;
    result.setLength(static_cast<unsigned int>(values.size() * 3));
    for (unsigned int i = 0; i < values.size(); ++i) {
        const MVector& value = values[i];
        const unsigned int base = i * 3;
        result[base] = value.x;
        result[base + 1] = value.y;
        result[base + 2] = value.z;
    }
    return result;
}

bool decodeVectors(const MObject& dataObject, size_t pointCount, std::vector<MVector>& values)
{
    if (dataObject.isNull()) {
        return false;
    }

    MStatus status;
    MFnDoubleArrayData arrayData(dataObject, &status);
    if (!status) {
        return false;
    }

    MDoubleArray array = arrayData.array(&status);
    if (!status || array.length() != pointCount * 3) {
        return false;
    }

    values.resize(pointCount);
    for (unsigned int i = 0; i < pointCount; ++i) {
        const unsigned int base = i * 3;
        values[i] = MVector(array[base], array[base + 1], array[base + 2]);
    }
    return true;
}
}

cpfDynamicMeshDeformer::cpfDynamicMeshDeformer() = default;
cpfDynamicMeshDeformer::~cpfDynamicMeshDeformer() = default;

void* cpfDynamicMeshDeformer::creator()
{
    return new cpfDynamicMeshDeformer();
}

cpfDynamicMeshDeformer::SchedulingType cpfDynamicMeshDeformer::schedulingType() const
{
    return kSerial;
}

void cpfDynamicMeshDeformer::getCacheSetup(
    const MEvaluationNode& evalNode,
    MNodeCacheDisablingInfo& disablingInfo,
    MNodeCacheSetupInfo& cacheSetupInfo,
    MObjectArray& monitoredAttributes) const
{
    disablingInfo.reset();
    cacheSetupInfo.setPreference(MNodeCacheSetupInfo::kWantToCacheByDefault, true);
    cacheSetupInfo.setRequirement(MNodeCacheSetupInfo::kSimulationSupport, true);
    monitoredAttributes.append(s_time);
    monitoredAttributes.append(s_resetTime);
}

void cpfDynamicMeshDeformer::configCache(const MEvaluationNode& evalNode, MCacheSchema& cacheSchema) const
{
    cacheSchema.add(s_simPositions);
    cacheSchema.add(s_simVelocities);
}

MTimeRange cpfDynamicMeshDeformer::transformInvalidationRange(const MPlug& source, const MTimeRange& input) const
{
    return input;
}

MStatus cpfDynamicMeshDeformer::initialize()
{
    MFnNumericAttribute nAttr;
    MFnUnitAttribute uAttr;
    MFnMatrixAttribute mAttr;
    MFnTypedAttribute tAttr;
    MFnCompoundAttribute cAttr;

    s_resetTime = uAttr.create("resetTime", "rt", MFnUnitAttribute::kTime, 1.0);
    uAttr.setKeyable(true);

    s_time = uAttr.create("time", "t", MFnUnitAttribute::kTime, 0.0);
    uAttr.setKeyable(false);
    uAttr.setHidden(true);

    s_fps = nAttr.create("fps", "fps", MFnNumericData::kDouble, 60.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(1.0);
    nAttr.setMax(240.0);

    s_gravity = nAttr.create("gravity", "grav", MFnNumericData::kDouble, 98.0);
    nAttr.setKeyable(true);
    nAttr.setSoftMax(980.0);

    s_damping = nAttr.create("damping", "damp", MFnNumericData::kDouble, 0.92);
    nAttr.setKeyable(true);
    nAttr.setMin(0.0);
    nAttr.setSoftMax(2.0);

    s_minStraight = nAttr.create("minStraight", "ms", MFnNumericData::kDouble, 0.5);
    nAttr.setKeyable(true);
    nAttr.setMin(0.0);
    nAttr.setSoftMax(1.0);

    s_iterations = nAttr.create("iterations", "iter", MFnNumericData::kInt, 100);
    nAttr.setKeyable(true);
    nAttr.setMin(1);
    nAttr.setMax(100);
    nAttr.setSoftMax(100);

    s_substeps = nAttr.create("substeps", "sub", MFnNumericData::kInt, 1);
    nAttr.setKeyable(true);
    nAttr.setMin(1);
    nAttr.setMax(100);
    nAttr.setSoftMax(12);

    s_collisionRadius = nAttr.create("collisionRadius", "cr", MFnNumericData::kDouble, 0.0);
    nAttr.setKeyable(true);
    nAttr.setMin(0.0);

    s_groundHeight = nAttr.create("groundHeight", "gh", MFnNumericData::kDouble, -10.0);
    nAttr.setKeyable(true);
    nAttr.setMin(-999999999.0);
    nAttr.setMax(999999999.0);

    s_sphereColMatrix = mAttr.create("sphereColMatrix", "scm");
    mAttr.setKeyable(false);
    mAttr.setHidden(true);

    s_sphereColRadius = nAttr.create("sphereColRadius", "scr", MFnNumericData::kDouble, 1.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);

    s_sphereColFriction = nAttr.create("sphereColFriction", "scf", MFnNumericData::kDouble, 0.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);
    nAttr.setMax(1.0);

    s_sphereCollider = cAttr.create("sphereCollider", "sc");
    cAttr.setArray(true);
    cAttr.addChild(s_sphereColMatrix);
    cAttr.addChild(s_sphereColRadius);
    cAttr.addChild(s_sphereColFriction);
    cAttr.setReadable(true);
    cAttr.setHidden(true);
    cAttr.setUsesArrayDataBuilder(true);

    s_cylinderColMatrix = mAttr.create("cylinderColMatrix", "ccm");
    mAttr.setKeyable(false);
    mAttr.setHidden(true);

    s_cylinderColFriction = nAttr.create("cylinderColFriction", "ccf", MFnNumericData::kDouble, 0.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);
    nAttr.setMax(1.0);

    s_cylinderCollider = cAttr.create("cylinderCollider", "cc");
    cAttr.setArray(true);
    cAttr.addChild(s_cylinderColMatrix);
    cAttr.addChild(s_cylinderColFriction);
    cAttr.setReadable(true);
    cAttr.setHidden(true);
    cAttr.setUsesArrayDataBuilder(true);

    s_windMatrix = mAttr.create("windMatrix", "wm");
    mAttr.setKeyable(false);
    mAttr.setHidden(true);

    s_windEnable = nAttr.create("windEnable", "we", MFnNumericData::kBoolean, false);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);

    s_windFactor = nAttr.create("windFactor", "wf", MFnNumericData::kDouble, 10.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);

    s_windEnableTurbulence = nAttr.create("windEnableTurbulence", "wet", MFnNumericData::kBoolean, true);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);

    s_windTurbulenceSeed = nAttr.create("windTurbulenceSeed", "wtsd", MFnNumericData::kInt, 0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);

    s_windTurbulenceStrength = nAttr.create("windTurbulenceStrength", "wts", MFnNumericData::kDouble, 10.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);

    s_windTurbulenceVectorChangeScale = nAttr.create("windTurbulenceVectorChangeScale", "wtvcs", MFnNumericData::kDouble, 0.05);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);

    s_windTurbulenceVectorChangeMax = nAttr.create("windTurbulenceVectorChangeMax", "wtvcm", MFnNumericData::kDouble, 0.1);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);

    s_windField = cAttr.create("windField", "wfld");
    cAttr.setArray(true);
    cAttr.addChild(s_windMatrix);
    cAttr.addChild(s_windEnable);
    cAttr.addChild(s_windFactor);
    cAttr.addChild(s_windEnableTurbulence);
    cAttr.addChild(s_windTurbulenceSeed);
    cAttr.addChild(s_windTurbulenceStrength);
    cAttr.addChild(s_windTurbulenceVectorChangeScale);
    cAttr.addChild(s_windTurbulenceVectorChangeMax);
    cAttr.setReadable(true);
    cAttr.setHidden(true);
    cAttr.setUsesArrayDataBuilder(true);

    s_pinTargetIndex = nAttr.create("pinTargetIndex", "pti", MFnNumericData::kInt, -1);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(-1);

    s_pinTargetMatrix = mAttr.create("pinTargetMatrix", "ptm");
    mAttr.setKeyable(false);
    mAttr.setHidden(true);

    s_pinTargetRestMatrix = mAttr.create("pinTargetRestMatrix", "ptrm");
    mAttr.setKeyable(false);
    mAttr.setHidden(true);

    s_pinTargetUseRestMatrix = nAttr.create("pinTargetUseRestMatrix", "pturm", MFnNumericData::kBoolean, false);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);

    s_pinTargetStrength = nAttr.create("pinTargetStrength", "pts", MFnNumericData::kDouble, 1.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);
    nAttr.setMax(1.0);

    s_pinTargetSmooth = nAttr.create("pinTargetSmooth", "ptsm", MFnNumericData::kDouble, 0.0);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setMin(0.0);

    s_pinTargetWeights = tAttr.create("pinTargetWeights", "ptw", MFnData::kDoubleArray);
    tAttr.setKeyable(false);
    tAttr.setHidden(true);
    tAttr.setStorable(true);
    tAttr.setWritable(true);

    s_pinTarget = cAttr.create("pinTarget", "pt");
    cAttr.setArray(true);
    cAttr.addChild(s_pinTargetIndex);
    cAttr.addChild(s_pinTargetMatrix);
    cAttr.addChild(s_pinTargetRestMatrix);
    cAttr.addChild(s_pinTargetUseRestMatrix);
    cAttr.addChild(s_pinTargetStrength);
    cAttr.addChild(s_pinTargetSmooth);
    cAttr.addChild(s_pinTargetWeights);
    cAttr.setReadable(true);
    cAttr.setHidden(true);
    cAttr.setUsesArrayDataBuilder(true);

    s_simPositions = tAttr.create("simPositions", "simpos", MFnData::kDoubleArray);
    tAttr.setKeyable(false);
    tAttr.setHidden(true);
    tAttr.setReadable(true);
    tAttr.setWritable(false);
    tAttr.setStorable(false);
    tAttr.setCached(true);

    s_simVelocities = tAttr.create("simVelocities", "simvel", MFnData::kDoubleArray);
    tAttr.setKeyable(false);
    tAttr.setHidden(true);
    tAttr.setReadable(true);
    tAttr.setWritable(false);
    tAttr.setStorable(false);
    tAttr.setCached(true);

    addAttribute(s_resetTime);
    addAttribute(s_gravity);
    addAttribute(s_damping);
    addAttribute(s_minStraight);
    addAttribute(s_iterations);
    addAttribute(s_substeps);
    addAttribute(s_collisionRadius);
    addAttribute(s_groundHeight);
    addAttribute(s_time);
    addAttribute(s_fps);
    addAttribute(s_sphereCollider);
    addAttribute(s_cylinderCollider);
    addAttribute(s_windField);
    addAttribute(s_pinTarget);
    addAttribute(s_simPositions);
    addAttribute(s_simVelocities);

    setAffects(s_resetTime);
    setAffects(s_gravity);
    setAffects(s_damping);
    setAffects(s_minStraight);
    setAffects(s_iterations);
    setAffects(s_substeps);
    setAffects(s_collisionRadius);
    setAffects(s_groundHeight);
    setAffects(s_time);
    setAffects(s_fps);
    setAffects(s_sphereColMatrix);
    setAffects(s_sphereColRadius);
    setAffects(s_sphereColFriction);
    setAffects(s_sphereCollider);
    setAffects(s_cylinderColMatrix);
    setAffects(s_cylinderColFriction);
    setAffects(s_cylinderCollider);
    setAffects(s_windMatrix);
    setAffects(s_windEnable);
    setAffects(s_windFactor);
    setAffects(s_windEnableTurbulence);
    setAffects(s_windTurbulenceSeed);
    setAffects(s_windTurbulenceStrength);
    setAffects(s_windTurbulenceVectorChangeScale);
    setAffects(s_windTurbulenceVectorChangeMax);
    setAffects(s_windField);
    setAffects(s_pinTargetIndex);
    setAffects(s_pinTargetMatrix);
    setAffects(s_pinTargetRestMatrix);
    setAffects(s_pinTargetUseRestMatrix);
    setAffects(s_pinTargetStrength);
    setAffects(s_pinTargetSmooth);
    setAffects(s_pinTargetWeights);
    setAffects(s_pinTarget);

    return MS::kSuccess;
}

bool cpfDynamicMeshDeformer::extractInputGeometry(MDataBlock& block, unsigned int multiIndex, MObject& geomObj, GeometryKind& kind) const
{
    geomObj = MObject();
    kind = GeometryKind::Unknown;

    MStatus status;
    MArrayDataHandle inputArray = block.outputArrayValue(input, &status);
    if (!status) {
        return false;
    }

    status = inputArray.jumpToElement(multiIndex);
    if (!status) {
        status = inputArray.jumpToArrayElement(multiIndex);
        if (!status) {
            return false;
        }
    }

    MDataHandle inputHandle = inputArray.outputValue(&status);
    if (!status) {
        return false;
    }

    MDataHandle geomHandle = inputHandle.child(inputGeom);

    geomObj = geomHandle.asMesh();
    if (!geomObj.isNull()) {
        kind = GeometryKind::Mesh;
        return true;
    }

    geomObj = geomHandle.asNurbsCurve();
    if (!geomObj.isNull()) {
        kind = GeometryKind::Curve;
        return true;
    }

    return false;
}

bool cpfDynamicMeshDeformer::rebuildState(const MObject& geomObj, const std::vector<MVector>& baseWorld, GeometryKind kind)
{
    MStatus status;
    const int vertexCount = static_cast<int>(baseWorld.size());
    if (vertexCount <= 0) {
        return false;
    }

    if (kind == GeometryKind::Unknown) {
        return false;
    }

    auto normalizedPair = [](int a, int b) {
        return std::make_pair(std::min(a, b), std::max(a, b));
    };

    auto addEdgeConstraint = [&](std::vector<Edge>& edges, std::set<std::pair<int, int>>& seen, int a, int b) {
        if (a < 0 || b < 0 || a >= vertexCount || b >= vertexCount || a == b) {
            return;
        }
        const std::pair<int, int> key = normalizedPair(a, b);
        if (seen.find(key) != seen.end()) {
            return;
        }
        seen.insert(key);
        const double restLength = (baseWorld[static_cast<size_t>(key.second)] - baseWorld[static_cast<size_t>(key.first)]).length();
        if (restLength > 1.0e-8) {
            edges.push_back({ key.first, key.second, restLength });
        }
    };

    std::set<std::pair<int, int>> springSeen;
    std::set<std::pair<int, int>> straightSeen;
    m_springEdges.clear();
    m_straightEdges.clear();
    m_topologyNeighbors.assign(static_cast<size_t>(vertexCount), std::vector<int>());

    int edgeCount = 0;
    int polygonCount = 0;

    if (kind == GeometryKind::Mesh) {
        MFnMesh meshFn(geomObj, &status);
        if (!status) {
            return false;
        }

        const int meshVertexCount = meshFn.numVertices(&status);
        if (!status || meshVertexCount <= 0 || meshVertexCount != vertexCount) {
            return false;
        }

        edgeCount = meshFn.numEdges(&status);
        if (!status) {
            return false;
        }

        polygonCount = meshFn.numPolygons(&status);
        if (!status) {
            return false;
        }

        std::map<std::pair<int, int>, std::vector<int>> edgeFaces;
        std::vector<std::vector<int>> faceVertices;
        faceVertices.reserve(static_cast<size_t>(polygonCount));
        m_springEdges.reserve(static_cast<size_t>(edgeCount));

        for (int edgeIndex = 0; edgeIndex < edgeCount; ++edgeIndex) {
            int2 vertices;
            status = meshFn.getEdgeVertices(edgeIndex, vertices);
            if (!status) {
                continue;
            }

            addEdgeConstraint(m_springEdges, springSeen, vertices[0], vertices[1]);
            if (vertices[0] >= 0 && vertices[1] >= 0 && vertices[0] < vertexCount && vertices[1] < vertexCount && vertices[0] != vertices[1]) {
                m_topologyNeighbors[static_cast<size_t>(vertices[0])].push_back(vertices[1]);
                m_topologyNeighbors[static_cast<size_t>(vertices[1])].push_back(vertices[0]);
            }
        }

        for (int polyIndex = 0; polyIndex < polygonCount; ++polyIndex) {
            MIntArray rawVertices;
            status = meshFn.getPolygonVertices(polyIndex, rawVertices);
            if (!status || rawVertices.length() < 3) {
                continue;
            }

            std::vector<int> vertices;
            vertices.reserve(rawVertices.length());
            for (unsigned int i = 0; i < rawVertices.length(); ++i) {
                const int v = rawVertices[i];
                if (v >= 0 && v < vertexCount) {
                    vertices.push_back(v);
                }
            }
            if (vertices.size() < 3) {
                continue;
            }

            const int storedFaceIndex = static_cast<int>(faceVertices.size());
            faceVertices.push_back(vertices);
            const size_t faceSize = vertices.size();
            for (size_t i = 0; i < faceSize; ++i) {
                const int a = vertices[i];
                const int b = vertices[(i + 1) % faceSize];
                edgeFaces[normalizedPair(a, b)].push_back(storedFaceIndex);
            }

            if (faceSize == 4) {
                addEdgeConstraint(m_springEdges, springSeen, vertices[0], vertices[2]);
                addEdgeConstraint(m_springEdges, springSeen, vertices[1], vertices[3]);
            } else if (faceSize > 4) {
                for (size_t a = 0; a < faceSize; ++a) {
                    for (size_t b = a + 2; b < faceSize; ++b) {
                        if (a == 0 && b == faceSize - 1) {
                            continue;
                        }
                        addEdgeConstraint(m_springEdges, springSeen, vertices[a], vertices[b]);
                    }
                }
            }
        }

        for (const auto& entry : edgeFaces) {
            const std::vector<int>& faces = entry.second;
            if (faces.size() < 2) {
                continue;
            }

            const int edgeA = entry.first.first;
            const int edgeB = entry.first.second;
            const std::vector<int>& faceA = faceVertices[static_cast<size_t>(faces[0])];
            const std::vector<int>& faceB = faceVertices[static_cast<size_t>(faces[1])];
            for (int x : faceA) {
                if (x == edgeA || x == edgeB) {
                    continue;
                }
                for (int y : faceB) {
                    if (y == edgeA || y == edgeB) {
                        continue;
                    }
                    addEdgeConstraint(m_straightEdges, straightSeen, x, y);
                }
            }
        }
    } else if (kind == GeometryKind::Curve) {
        edgeCount = std::max(0, vertexCount - 1);
        polygonCount = 0;
        m_springEdges.reserve(static_cast<size_t>(edgeCount));

        for (int i = 0; i + 1 < vertexCount; ++i) {
            addEdgeConstraint(m_springEdges, springSeen, i, i + 1);
            m_topologyNeighbors[static_cast<size_t>(i)].push_back(i + 1);
            m_topologyNeighbors[static_cast<size_t>(i + 1)].push_back(i);
        }
        for (int i = 0; i + 2 < vertexCount; ++i) {
            addEdgeConstraint(m_straightEdges, straightSeen, i, i + 2);
        }
    } else {
        return false;
    }

    for (std::vector<int>& neighbors : m_topologyNeighbors) {
        std::sort(neighbors.begin(), neighbors.end());
        neighbors.erase(std::unique(neighbors.begin(), neighbors.end()), neighbors.end());
        neighbors.erase(std::remove_if(neighbors.begin(), neighbors.end(), [](int value) { return value < 0; }), neighbors.end());
    }

    m_geometryKind = kind;
    m_vertexCount = vertexCount;
    m_edgeCount = edgeCount;
    m_polygonCount = polygonCount;
    m_positions = baseWorld;
    m_velocities.assign(baseWorld.size(), MVector());
    m_initialized = true;
    return true;
}

void cpfDynamicMeshDeformer::readSphereColliders(MDataBlock& block, std::vector<SphereCollider>& colliders) const
{
    colliders.clear();

    MStatus status;
    MArrayDataHandle sphereArray = block.inputArrayValue(s_sphereCollider, &status);
    if (!status) {
        return;
    }

    const unsigned int count = sphereArray.elementCount(&status);
    if (!status) {
        return;
    }

    colliders.reserve(count);
    for (unsigned int i = 0; i < count; ++i) {
        status = sphereArray.jumpToArrayElement(i);
        if (!status) {
            continue;
        }

        MDataHandle sphereHandle = sphereArray.inputValue(&status);
        if (!status) {
            continue;
        }

        const MMatrix& matrix = sphereHandle.child(s_sphereColMatrix).asMatrix();
        const double inputRadius = sphereHandle.child(s_sphereColRadius).asDouble();
        const double friction = clampDouble(sphereHandle.child(s_sphereColFriction).asDouble(), 0.0, 1.0);
        if (inputRadius <= 0.0) {
            continue;
        }

        MTransformationMatrix transform(matrix);
        double scale[3] = { 1.0, 1.0, 1.0 };
        transform.getScale(scale, MSpace::kWorld);
        const double radiusScale = std::max(std::abs(scale[0]), std::max(std::abs(scale[1]), std::abs(scale[2])));

        SphereCollider collider;
        collider.center = transform.getTranslation(MSpace::kWorld);
        collider.radius = inputRadius * radiusScale;
        collider.friction = friction;
        colliders.push_back(collider);
    }
}

void cpfDynamicMeshDeformer::readCylinderColliders(MDataBlock& block, std::vector<CylinderCollider>& colliders) const
{
    colliders.clear();

    MStatus status;
    MArrayDataHandle cylinderArray = block.inputArrayValue(s_cylinderCollider, &status);
    if (!status) {
        return;
    }

    const unsigned int count = cylinderArray.elementCount(&status);
    if (!status) {
        return;
    }

    colliders.reserve(count);
    for (unsigned int i = 0; i < count; ++i) {
        status = cylinderArray.jumpToArrayElement(i);
        if (!status) {
            continue;
        }

        MDataHandle cylinderHandle = cylinderArray.inputValue(&status);
        if (!status) {
            continue;
        }

        const MMatrix& matrix = cylinderHandle.child(s_cylinderColMatrix).asMatrix();
        const double friction = clampDouble(cylinderHandle.child(s_cylinderColFriction).asDouble(), 0.0, 1.0);
        const MVector xAxis(matrix[0][0], matrix[0][1], matrix[0][2]);
        const MVector yAxis(matrix[1][0], matrix[1][1], matrix[1][2]);
        const MVector zAxis(matrix[2][0], matrix[2][1], matrix[2][2]);
        const double radius = std::max(xAxis.length(), zAxis.length());
        const double halfHeight = yAxis.length() * 0.5;
        if (radius <= 1.0e-8 || halfHeight <= 1.0e-8) {
            continue;
        }

        MTransformationMatrix transform(matrix);
        const MVector center = transform.getTranslation(MSpace::kWorld);
        const MVector axis = safeNormal(yAxis);

        CylinderCollider collider;
        collider.a = center - (axis * halfHeight);
        collider.b = center + (axis * halfHeight);
        collider.radius = radius;
        collider.friction = friction;
        colliders.push_back(collider);
    }
}

void cpfDynamicMeshDeformer::readWindFields(MDataBlock& block, std::vector<WindField>& winds) const
{
    winds.clear();

    MStatus status;
    MArrayDataHandle windArray = block.inputArrayValue(s_windField, &status);
    if (!status) {
        return;
    }

    const unsigned int count = windArray.elementCount(&status);
    if (!status) {
        return;
    }

    winds.reserve(count);
    for (unsigned int i = 0; i < count; ++i) {
        status = windArray.jumpToArrayElement(i);
        if (!status) {
            continue;
        }

        MDataHandle windHandle = windArray.inputValue(&status);
        if (!status) {
            continue;
        }

        WindField wind;
        wind.enable = windHandle.child(s_windEnable).asBool();
        if (!wind.enable) {
            continue;
        }

        const MMatrix& matrix = windHandle.child(s_windMatrix).asMatrix();
        const MVector zAxis(matrix[2][0], matrix[2][1], matrix[2][2]);
        const double scaleMultiplier = std::max(0.0, zAxis.length());
        wind.direction = safeNormal(
            -zAxis,
            MVector(0.0, 0.0, -1.0)
        );
        wind.factor = std::max(0.0, windHandle.child(s_windFactor).asDouble()) * scaleMultiplier;
        wind.enableTurbulence = windHandle.child(s_windEnableTurbulence).asBool();
        wind.turbulenceSeed = windHandle.child(s_windTurbulenceSeed).asInt();
        wind.turbulenceStrength = std::max(0.0, windHandle.child(s_windTurbulenceStrength).asDouble()) * scaleMultiplier;
        wind.turbulenceVectorChangeScale = std::max(0.0, windHandle.child(s_windTurbulenceVectorChangeScale).asDouble());
        wind.turbulenceVectorChangeMax = std::max(0.0, windHandle.child(s_windTurbulenceVectorChangeMax).asDouble());

        if (wind.factor > 1.0e-5 || (wind.enableTurbulence && wind.turbulenceStrength > 1.0e-5)) {
            winds.push_back(wind);
        }
    }
}

void cpfDynamicMeshDeformer::readPinTargets(MDataBlock& block, std::vector<PinTarget>& pins) const
{
    pins.clear();

    MStatus status;
    MArrayDataHandle pinArray = block.inputArrayValue(s_pinTarget, &status);
    if (!status) {
        return;
    }

    const unsigned int count = pinArray.elementCount(&status);
    if (!status) {
        return;
    }

    pins.reserve(count);
    for (unsigned int i = 0; i < count; ++i) {
        status = pinArray.jumpToArrayElement(i);
        if (!status) {
            continue;
        }

        MDataHandle pinHandle = pinArray.inputValue(&status);
        if (!status) {
            continue;
        }

        PinTarget pin;
        pin.index = pinHandle.child(s_pinTargetIndex).asInt();
        if (pin.index < 0) {
            continue;
        }

        const MMatrix& matrix = pinHandle.child(s_pinTargetMatrix).asMatrix();
        pin.matrix = matrix;
        MTransformationMatrix transform(matrix);
        pin.position = transform.getTranslation(MSpace::kWorld);
        pin.rotation = transform.rotation();
        pin.useRestMatrix = pinHandle.child(s_pinTargetUseRestMatrix).asBool();
        if (pin.useRestMatrix) {
            const MMatrix& restMatrix = pinHandle.child(s_pinTargetRestMatrix).asMatrix();
            pin.restInverseMatrix = restMatrix.inverse();
        }
        pin.strength = clampDouble(pinHandle.child(s_pinTargetStrength).asDouble(), 0.0, 1.0);
        pin.smooth = std::max(0.0, pinHandle.child(s_pinTargetSmooth).asDouble());
        MStatus weightStatus;
        MObject weightDataObj = pinHandle.child(s_pinTargetWeights).data();
        if (!weightDataObj.isNull()) {
            MFnDoubleArrayData weightData(weightDataObj, &weightStatus);
            if (weightStatus) {
                MDoubleArray values = weightData.array(&weightStatus);
                if (weightStatus && values.length() > 0) {
                    pin.weights.resize(values.length());
                    for (unsigned int wi = 0; wi < values.length(); ++wi) {
                        pin.weights[static_cast<size_t>(wi)] = clampDouble(values[wi], 0.0, 1.0);
                    }
                }
            }
        }
        if (pin.strength > 1.0e-5) {
            pins.push_back(pin);
        }
    }
}

void cpfDynamicMeshDeformer::computePinInfluences(
    const PinTarget& pin,
    const std::vector<MVector>& baseWorld,
    size_t pointCount,
    std::vector<double>& influences) const
{
    influences.assign(pointCount, 0.0);
    if (pin.index < 0 || static_cast<size_t>(pin.index) >= pointCount || baseWorld.size() < pointCount) {
        return;
    }

    const size_t pinIndex = static_cast<size_t>(pin.index);
    if (pin.weights.size() >= pointCount) {
        for (size_t i = 0; i < pointCount; ++i) {
            influences[i] = clampDouble(pin.weights[i], 0.0, 1.0);
        }
        return;
    }

    influences[pinIndex] = 1.0;
    if (pin.smooth <= 1.0e-5) {
        return;
    }

    const double radius = pin.smooth;
    const MVector center = baseWorld[pinIndex];
    for (size_t i = 0; i < pointCount; ++i) {
        double influence = 0.0;
        if (i == pinIndex) {
            influence = 1.0;
        } else {
            const double distance = (baseWorld[i] - center).length();
            if (distance <= radius) {
                influence = std::max(0.0, 1.0 - (distance / radius));
            }
        }
        influences[i] = std::max(influences[i], influence);
    }
}

void cpfDynamicMeshDeformer::applyPinTargets(
    std::vector<MVector>& positions,
    std::vector<MVector>& velocities,
    const std::vector<PinTarget>& pins,
    const std::vector<MVector>& baseWorld,
    size_t pointCount) const
{
    for (const PinTarget& pin : pins) {
        if (pin.index < 0 || static_cast<size_t>(pin.index) >= pointCount) {
            continue;
        }

        const size_t pinIndex = static_cast<size_t>(pin.index);
        const MVector pinBase = pinIndex < baseWorld.size() ? baseWorld[pinIndex] : positions[pinIndex];
        std::vector<double> influences;
        computePinInfluences(pin, baseWorld, pointCount, influences);

        auto applyInfluence = [&](size_t index, double influence) {
            if (index >= pointCount || influence <= 1.0e-5) {
                return;
            }
            const MVector baseOffset = index < baseWorld.size() ? baseWorld[index] - pinBase : MVector();
            MVector target = pin.position + baseOffset.rotateBy(pin.rotation);
            if (pin.useRestMatrix && index < baseWorld.size()) {
                target = MVector(MPoint(baseWorld[index]) * pin.restInverseMatrix * pin.matrix);
            }
            MVector& position = positions[index];
            const double amount = clampDouble(pin.strength * influence, 0.0, 1.0);
            position += (target - position) * amount;
            velocities[index] *= (1.0 - amount);
            if (amount >= 0.999) {
                velocities[index] = MVector();
            }
        };

        for (size_t i = 0; i < pointCount; ++i) {
            applyInfluence(i, influences[i]);
        }
    }
}

void cpfDynamicMeshDeformer::applyCollisions(
    std::vector<MVector>& positions,
    const std::vector<double>& weights,
    const std::vector<SphereCollider>& sphereColliders,
    const std::vector<CylinderCollider>& cylinderColliders,
    double collisionRadius,
    double groundHeight) const
{
    for (size_t i = 0; i < positions.size(); ++i) {
        if (weights[i] <= 1.0e-5) {
            continue;
        }

        for (const SphereCollider& collider : sphereColliders) {
            const double minDistance = collider.radius + collisionRadius;
            if (minDistance <= 0.0) {
                continue;
            }

            MVector delta = positions[i] - collider.center;
            const double lenSq = delta * delta;
            if (lenSq < minDistance * minDistance) {
                positions[i] = collider.center + safeNormal(delta) * minDistance;
            }
        }

        for (const CylinderCollider& collider : cylinderColliders) {
            const double minDistance = collider.radius + collisionRadius;
            if (minDistance <= 0.0) {
                continue;
            }

            const MVector correction = cylinderCollisionCorrection(positions[i], collider, minDistance);
            if ((correction * correction) > 1.0e-12) {
                positions[i] += correction;
            }
        }

        const double minY = groundHeight + collisionRadius;
        if (positions[i].y < minY) {
            positions[i].y = minY;
        }
    }
}

MVector cpfDynamicMeshDeformer::cylinderCollisionCorrection(
    const MVector& point,
    const CylinderCollider& collider,
    double minDistance) const
{
    const MVector axisVector = collider.b - collider.a;
    const double height = axisVector.length();
    if (height <= 1.0e-8 || minDistance <= 0.0) {
        return MVector();
    }

    const MVector axis = axisVector / height;
    const MVector rel = point - collider.a;
    const double h = rel * axis;
    if (h < 0.0 || h > height) {
        return MVector();
    }

    const MVector radial = rel - (axis * h);
    const double radialLen = radial.length();
    if (radialLen >= minDistance) {
        return MVector();
    }

    const double sidePen = minDistance - radialLen;
    const double bottomPen = h;
    const double topPen = height - h;
    const double capPen = std::min(bottomPen, topPen);
    const double slop = std::max(1.0e-5, minDistance * 1.0e-4);

    if (capPen < sidePen) {
        return (bottomPen < topPen ? -axis : axis) * (capPen + slop);
    }

    MVector fallback = axis ^ MVector::xAxis;
    if (fallback.length() <= 1.0e-8) {
        fallback = axis ^ MVector::zAxis;
    }
    return safeNormal(radial, safeNormal(fallback, MVector::yAxis)) * (sidePen + slop);
}

bool cpfDynamicMeshDeformer::cylinderContactNormal(
    const MVector& point,
    const CylinderCollider& collider,
    double minDistance,
    MVector& normal) const
{
    const MVector axisVector = collider.b - collider.a;
    const double height = axisVector.length();
    if (height <= 1.0e-8 || minDistance <= 0.0) {
        return false;
    }

    const MVector axis = axisVector / height;
    const MVector rel = point - collider.a;
    const double h = rel * axis;
    const double slop = std::max(1.0e-5, minDistance * 1.0e-3);
    if (h < -slop || h > height + slop) {
        return false;
    }

    const double clampedH = clampDouble(h, 0.0, height);
    const MVector radial = rel - (axis * clampedH);
    const double radialLen = radial.length();
    if (radialLen > minDistance + slop) {
        return false;
    }

    if (h <= slop) {
        normal = -axis;
        return true;
    }
    if ((height - h) <= slop) {
        normal = axis;
        return true;
    }

    MVector fallback = axis ^ MVector::xAxis;
    if (fallback.length() <= 1.0e-8) {
        fallback = axis ^ MVector::zAxis;
    }
    normal = safeNormal(radial, safeNormal(fallback, MVector::yAxis));
    return true;
}

void cpfDynamicMeshDeformer::applyContactFriction(
    std::vector<MVector>& positions,
    const std::vector<MVector>& previousPositions,
    const std::vector<double>& weights,
    const std::vector<SphereCollider>& sphereColliders,
    const std::vector<CylinderCollider>& cylinderColliders,
    double collisionRadius) const
{
    if ((sphereColliders.empty() && cylinderColliders.empty()) || positions.size() != previousPositions.size()) {
        return;
    }

    for (size_t i = 0; i < positions.size(); ++i) {
        if (weights[i] <= 1.0e-5) {
            continue;
        }

        const MVector displacement = positions[i] - previousPositions[i];
        if ((displacement * displacement) <= 1.0e-12) {
            continue;
        }

        double bestFriction = 0.0;
        MVector bestNormal = MVector::yAxis;

        for (const SphereCollider& collider : sphereColliders) {
            const double friction = clampDouble(collider.friction, 0.0, 1.0);
            const double minDistance = collider.radius + collisionRadius;
            if (friction <= 1.0e-5 || minDistance <= 0.0) {
                continue;
            }

            const MVector delta = positions[i] - collider.center;
            const double distance = delta.length();
            const double slop = std::max(1.0e-5, minDistance * 1.0e-3);
            if (distance <= minDistance + slop && friction > bestFriction) {
                bestFriction = friction;
                bestNormal = safeNormal(delta, MVector::yAxis);
            }
        }

        for (const CylinderCollider& collider : cylinderColliders) {
            const double friction = clampDouble(collider.friction, 0.0, 1.0);
            const double minDistance = collider.radius + collisionRadius;
            if (friction <= 1.0e-5 || minDistance <= 0.0 || friction <= bestFriction) {
                continue;
            }

            MVector normal;
            if (cylinderContactNormal(positions[i], collider, minDistance, normal)) {
                bestFriction = friction;
                bestNormal = normal;
            }
        }

        if (bestFriction <= 1.0e-5) {
            continue;
        }

        const MVector normalDisplacement = bestNormal * (displacement * bestNormal);
        const MVector tangentDisplacement = displacement - normalDisplacement;
        positions[i] -= tangentDisplacement * bestFriction;
    }
}

void cpfDynamicMeshDeformer::applySegmentCollisions(
    std::vector<MVector>& positions,
    const std::vector<double>& weights,
    const std::vector<SphereCollider>& sphereColliders,
    const std::vector<CylinderCollider>& cylinderColliders,
    double collisionRadius) const
{
    if ((sphereColliders.empty() && cylinderColliders.empty()) || m_springEdges.empty()) {
        return;
    }

    auto applyEdgeCorrection = [&](const Edge& edge, double t, const MVector& correction) {
        const size_t a = static_cast<size_t>(edge.a);
        const size_t b = static_cast<size_t>(edge.b);
        if (a >= positions.size() || b >= positions.size()) {
            return;
        }

        const double weightA = weights[a] * (1.0 - t);
        const double weightB = weights[b] * t;
        const double weightSum = weightA + weightB;
        if (weightSum <= 1.0e-5) {
            return;
        }

        positions[a] += correction * (weightA / weightSum);
        positions[b] += correction * (weightB / weightSum);
    };

    for (const Edge& edge : m_springEdges) {
        if (edge.a < 0 || edge.b < 0) {
            continue;
        }
        const size_t a = static_cast<size_t>(edge.a);
        const size_t b = static_cast<size_t>(edge.b);
        if (a >= positions.size() || b >= positions.size()) {
            continue;
        }

        const MVector p0 = positions[a];
        const MVector p1 = positions[b];
        const MVector edgeVector = p1 - p0;
        const double edgeLenSq = edgeVector * edgeVector;
        if (edgeLenSq <= 1.0e-8) {
            continue;
        }

        for (const SphereCollider& collider : sphereColliders) {
            const double minDistance = collider.radius + collisionRadius;
            if (minDistance <= 0.0) {
                continue;
            }

            const double t = clampDouble(((collider.center - p0) * edgeVector) / edgeLenSq, 0.0, 1.0);
            const MVector closest = p0 + (edgeVector * t);
            const MVector delta = closest - collider.center;
            const double lenSq = delta * delta;
            if (lenSq < minDistance * minDistance) {
                const MVector normal = safeNormal(delta, safeNormal(edgeVector ^ MVector::yAxis, MVector::xAxis));
                const double slop = std::max(1.0e-5, minDistance * 1.0e-4);
                const MVector correction = normal * ((minDistance - std::sqrt(std::max(0.0, lenSq))) + slop);
                applyEdgeCorrection(edge, t, correction);
            }
        }

        for (const CylinderCollider& collider : cylinderColliders) {
            const double minDistance = collider.radius + collisionRadius;
            if (minDistance <= 0.0) {
                continue;
            }

            const double edgeLength = std::sqrt(edgeLenSq);
            const int sampleCount = std::min(16, std::max(4, static_cast<int>(std::ceil(edgeLength / std::max(minDistance * 0.35, 1.0e-4)))));
            for (int sampleIndex = 0; sampleIndex <= sampleCount; ++sampleIndex) {
                const double edgeT = static_cast<double>(sampleIndex) / static_cast<double>(sampleCount);
                const MVector samplePoint = p0 + (edgeVector * edgeT);
                const MVector correction = cylinderCollisionCorrection(samplePoint, collider, minDistance);
                if ((correction * correction) > 1.0e-12) {
                    applyEdgeCorrection(edge, edgeT, correction);
                }
            }
        }
    }
}

MVector cpfDynamicMeshDeformer::windForceAt(
    const std::vector<WindField>& winds,
    const MVector& point,
    double frame,
    double fps) const
{
    MVector total;
    const double fpsScale = fps * fps / 9.8;
    for (const WindField& wind : winds) {
        if (!wind.enable) {
            continue;
        }

        MVector direction = wind.direction;
        MVector noise;
        if (wind.enableTurbulence) {
            noise = turbulenceNoise(point, frame, wind.turbulenceSeed, wind.turbulenceVectorChangeScale);
            if (wind.turbulenceVectorChangeMax > 1.0e-8) {
                direction = safeNormal(direction + (noise * wind.turbulenceVectorChangeMax), direction);
            }
        }

        total += direction * (wind.factor * fpsScale);
        if (wind.enableTurbulence && wind.turbulenceStrength > 1.0e-5) {
            total += noise * (wind.turbulenceStrength * fpsScale);
        }
    }
    return total;
}

bool cpfDynamicMeshDeformer::restoreStateFromCache(MDataBlock& block, size_t pointCount)
{
    MStatus status;
    MDataHandle positionsHandle = block.outputValue(s_simPositions, &status);
    if (!status) {
        return false;
    }
    MDataHandle velocitiesHandle = block.outputValue(s_simVelocities, &status);
    if (!status) {
        return false;
    }

    std::vector<MVector> cachedPositions;
    std::vector<MVector> cachedVelocities;
    if (!decodeVectors(positionsHandle.data(), pointCount, cachedPositions)) {
        return false;
    }
    if (!decodeVectors(velocitiesHandle.data(), pointCount, cachedVelocities)) {
        return false;
    }

    m_positions.swap(cachedPositions);
    m_velocities.swap(cachedVelocities);
    return true;
}

void cpfDynamicMeshDeformer::storeStateForCache(MDataBlock& block) const
{
    MStatus status;

    MFnDoubleArrayData positionsData;
    MObject positionsObject = positionsData.create(encodeVectors(m_positions), &status);
    if (status) {
        MDataHandle positionsHandle = block.outputValue(s_simPositions, &status);
        if (status) {
            positionsHandle.setMObject(positionsObject);
            positionsHandle.setClean();
            block.setClean(s_simPositions);
        }
    }

    MFnDoubleArrayData velocitiesData;
    MObject velocitiesObject = velocitiesData.create(encodeVectors(m_velocities), &status);
    if (status) {
        MDataHandle velocitiesHandle = block.outputValue(s_simVelocities, &status);
        if (status) {
            velocitiesHandle.setMObject(velocitiesObject);
            velocitiesHandle.setClean();
            block.setClean(s_simVelocities);
        }
    }
}

MStatus cpfDynamicMeshDeformer::deform(
    MDataBlock& block,
    MItGeometry& iter,
    const MMatrix& mat,
    unsigned int multiIndex)
{
    const float envelopeValue = static_cast<float>(clampDouble(block.inputValue(envelope).asFloat(), 0.0, 1.0));
    if (envelopeValue <= 0.0f) {
        return MS::kSuccess;
    }

    // Pulling time makes this node playback-capable when time1.outTime is connected.
    const MTime currentTime = block.inputValue(s_time).asTime();
    const MTime resetTime = block.inputValue(s_resetTime).asTime();
    const bool resetAtTime = currentTime.as(MTime::uiUnit()) <= resetTime.as(MTime::uiUnit()) + 1.0e-4;

    MObject geomObj;
    GeometryKind geomKind = GeometryKind::Unknown;
    if (!extractInputGeometry(block, multiIndex, geomObj, geomKind)) {
        return MS::kSuccess;
    }

    MStatus status;
    MPointArray baseLocalPoints;
    if (geomKind == GeometryKind::Mesh) {
        MFnMesh meshFn(geomObj, &status);
        if (!status) {
            return status;
        }
        status = meshFn.getPoints(baseLocalPoints, MSpace::kObject);
        if (!status) {
            return status;
        }
    } else if (geomKind == GeometryKind::Curve) {
        MFnNurbsCurve curveFn(geomObj, &status);
        if (!status) {
            return status;
        }
        status = curveFn.getCVs(baseLocalPoints, MSpace::kObject);
        if (!status) {
            return status;
        }
    } else {
        return MS::kSuccess;
    }

    const unsigned int pointCount = baseLocalPoints.length();
    if (pointCount == 0) {
        return MS::kSuccess;
    }

    std::vector<MVector> baseWorld(pointCount);
    for (unsigned int i = 0; i < pointCount; ++i) {
        baseWorld[i] = MVector(baseLocalPoints[i] * mat);
    }

    int edgeCount = 0;
    int polygonCount = 0;
    if (geomKind == GeometryKind::Mesh) {
        MFnMesh meshFn(geomObj, &status);
        if (!status) {
            return status;
        }
        edgeCount = meshFn.numEdges(&status);
        if (!status) {
            return status;
        }
        polygonCount = meshFn.numPolygons(&status);
        if (!status) {
            return status;
        }
    } else if (geomKind == GeometryKind::Curve) {
        edgeCount = pointCount > 0 ? static_cast<int>(pointCount - 1) : 0;
        polygonCount = 0;
    } else {
        return MS::kSuccess;
    }

    const bool topologyChanged =
        !m_initialized ||
        m_multiIndex != multiIndex ||
        m_geometryKind != geomKind ||
        m_vertexCount != static_cast<int>(pointCount) ||
        m_edgeCount != edgeCount ||
        m_polygonCount != polygonCount ||
        m_positions.size() != pointCount ||
        m_topologyNeighbors.size() != pointCount;

    if (resetAtTime || topologyChanged) {
        m_multiIndex = multiIndex;
        if (!rebuildState(geomObj, baseWorld, geomKind)) {
            return MS::kSuccess;
        }
    } else {
        restoreStateFromCache(block, pointCount);
    }

    const double fps = std::max(1.0, block.inputValue(s_fps).asDouble());
    const double dt = clampDouble(1.0 / fps, 1.0e-4, 0.1);

    const double gravity = block.inputValue(s_gravity).asDouble();
    const double damping = clampDouble(block.inputValue(s_damping).asDouble(), 0.0, 2.0);
    const double minStraight = clampDouble(block.inputValue(s_minStraight).asDouble(), 0.0, 1.0);
    const int solvePercent = std::max(1, std::min(100, block.inputValue(s_iterations).asInt()));
    const int substeps = std::max(1, block.inputValue(s_substeps).asInt());
    const double collisionRadius = std::max(0.0, block.inputValue(s_collisionRadius).asDouble());
    const double groundHeight = block.inputValue(s_groundHeight).asDouble();

    std::vector<SphereCollider> sphereColliders;
    readSphereColliders(block, sphereColliders);
    std::vector<CylinderCollider> cylinderColliders;
    readCylinderColliders(block, cylinderColliders);
    std::vector<WindField> windFields;
    readWindFields(block, windFields);
    std::vector<PinTarget> pinTargets;
    readPinTargets(block, pinTargets);

    std::vector<double> physicsWeights(pointCount, 1.0);
    for (unsigned int i = 0; i < pointCount; ++i) {
        physicsWeights[i] = weightValue(block, multiIndex, i) > 1.0e-5f ? 1.0 : 0.0;
    }

    std::vector<double> pinLocks(pointCount, 0.0);
    for (const PinTarget& pin : pinTargets) {
        std::vector<double> influences;
        computePinInfluences(pin, baseWorld, pointCount, influences);
        for (unsigned int i = 0; i < pointCount; ++i) {
            pinLocks[i] = std::max(pinLocks[i], clampDouble(pin.strength * influences[i], 0.0, 1.0));
        }
    }

    std::vector<double> weights = physicsWeights;
    for (unsigned int i = 0; i < pointCount; ++i) {
        weights[i] = std::max(weights[i], pinLocks[i]);
    }

    std::vector<double> solveWeights(pointCount, 1.0);
    for (unsigned int i = 0; i < pointCount; ++i) {
        solveWeights[i] = weights[i] * (1.0 - pinLocks[i]);
    }

    if (resetAtTime) {
        applyPinTargets(m_positions, m_velocities, pinTargets, baseWorld, pointCount);
        for (unsigned int i = 0; i < pointCount; ++i) {
            m_velocities[i] = MVector();
        }

        const MMatrix inverseMat = mat.inverse();
        for (iter.reset(); !iter.isDone(); iter.next()) {
            const int index = iter.index();
            if (index < 0 || index >= static_cast<int>(pointCount)) {
                continue;
            }
            const double finalWeight = envelopeValue > 0.0f ? weights[static_cast<size_t>(index)] : 0.0;
            const MPoint baseLocal = baseLocalPoints[static_cast<unsigned int>(index)];
            const MPoint simLocal = MPoint(m_positions[static_cast<size_t>(index)]) * inverseMat;
            const MPoint outPoint = baseLocal + ((simLocal - baseLocal) * finalWeight);
            iter.setPosition(outPoint);
        }
        storeStateForCache(block);
        return MS::kSuccess;
    }

    int topologyDepth = 1;
    if (m_topologyNeighbors.size() == pointCount) {
        std::vector<int> ringDepth(pointCount, -1);
        std::queue<int> ringQueue;
        bool hasDynamic = false;

        auto seedVertex = [&](unsigned int index) {
            if (ringDepth[static_cast<size_t>(index)] >= 0) {
                return;
            }
            ringDepth[static_cast<size_t>(index)] = 0;
            ringQueue.push(static_cast<int>(index));
        };

        for (unsigned int i = 0; i < pointCount; ++i) {
            if (solveWeights[i] <= 1.0e-5) {
                continue;
            }
            hasDynamic = true;
            bool touchesFixed = false;
            for (int neighbor : m_topologyNeighbors[static_cast<size_t>(i)]) {
                if (neighbor >= 0 && static_cast<unsigned int>(neighbor) < pointCount && physicsWeights[static_cast<size_t>(neighbor)] <= 1.0e-5) {
                    touchesFixed = true;
                    break;
                }
            }
            if (touchesFixed) {
                seedVertex(i);
            }
        }

        if (ringQueue.empty() && hasDynamic) {
            for (unsigned int i = 0; i < pointCount; ++i) {
                if (solveWeights[i] > 1.0e-5 && m_topologyNeighbors[static_cast<size_t>(i)].size() < 4) {
                    seedVertex(i);
                }
            }
        }

        if (ringQueue.empty() && hasDynamic) {
            for (unsigned int i = 0; i < pointCount; ++i) {
                if (solveWeights[i] > 1.0e-5) {
                    seedVertex(i);
                    break;
                }
            }
        }

        auto floodRings = [&]() {
            while (!ringQueue.empty()) {
                const int current = ringQueue.front();
                ringQueue.pop();
                if (current < 0 || static_cast<unsigned int>(current) >= pointCount) {
                    continue;
                }
                const int nextDepth = ringDepth[static_cast<size_t>(current)] + 1;
                for (int neighbor : m_topologyNeighbors[static_cast<size_t>(current)]) {
                    if (
                        neighbor < 0
                        || static_cast<unsigned int>(neighbor) >= pointCount
                        || solveWeights[static_cast<size_t>(neighbor)] <= 1.0e-5
                        || ringDepth[static_cast<size_t>(neighbor)] >= 0
                    ) {
                        continue;
                    }
                    ringDepth[static_cast<size_t>(neighbor)] = nextDepth;
                    ringQueue.push(neighbor);
                }
            }
        };

        floodRings();
        for (unsigned int i = 0; i < pointCount; ++i) {
            if (solveWeights[i] > 1.0e-5 && ringDepth[static_cast<size_t>(i)] < 0) {
                seedVertex(i);
                floodRings();
            }
        }

        for (unsigned int i = 0; i < pointCount; ++i) {
            if (solveWeights[i] <= 1.0e-5) {
                continue;
            }
            topologyDepth = std::max(topologyDepth, ringDepth[static_cast<size_t>(i)] + 1);
        }
    }
    const int adaptiveMaxIterations = std::min(5000, std::max(200, topologyDepth * 8));
    const int iterations = static_cast<int>(std::round((static_cast<double>(solvePercent) / 100.0) * static_cast<double>(adaptiveMaxIterations)));

    std::vector<double> boundaryHold(pointCount, 0.0);
    if (m_topologyNeighbors.size() == pointCount) {
        double edgeLengthSum = 0.0;
        int edgeLengthCount = 0;
        for (unsigned int i = 0; i < pointCount; ++i) {
            for (int neighbor : m_topologyNeighbors[static_cast<size_t>(i)]) {
                if (neighbor < 0 || static_cast<unsigned int>(neighbor) <= i || static_cast<unsigned int>(neighbor) >= pointCount) {
                    continue;
                }
                const double length = (baseWorld[static_cast<size_t>(neighbor)] - baseWorld[static_cast<size_t>(i)]).length();
                if (length > 1.0e-8) {
                    edgeLengthSum += length;
                    ++edgeLengthCount;
                }
            }
        }

        const double avgEdgeLength = edgeLengthCount > 0 ? edgeLengthSum / static_cast<double>(edgeLengthCount) : 1.0;
        const double holdRadius = std::max(avgEdgeLength * 4.0, 1.0e-6);
        std::vector<double> distances(pointCount, std::numeric_limits<double>::max());
        using QueueItem = std::pair<double, int>;
        std::priority_queue<QueueItem, std::vector<QueueItem>, std::greater<QueueItem>> queue;

        for (unsigned int i = 0; i < pointCount; ++i) {
            if (solveWeights[i] <= 1.0e-5) {
                continue;
            }
            bool touchesFixed = false;
            for (int neighbor : m_topologyNeighbors[static_cast<size_t>(i)]) {
                if (neighbor >= 0 && static_cast<unsigned int>(neighbor) < pointCount && physicsWeights[static_cast<size_t>(neighbor)] <= 1.0e-5) {
                    touchesFixed = true;
                    break;
                }
            }
            if (touchesFixed) {
                distances[static_cast<size_t>(i)] = 0.0;
                queue.push({ 0.0, static_cast<int>(i) });
            }
        }

        while (!queue.empty()) {
            const QueueItem current = queue.top();
            queue.pop();
            const double currentDistance = current.first;
            const int currentIndex = current.second;
            if (currentIndex < 0 || static_cast<unsigned int>(currentIndex) >= pointCount) {
                continue;
            }
            if (currentDistance > distances[static_cast<size_t>(currentIndex)] + 1.0e-8 || currentDistance > holdRadius) {
                continue;
            }
            for (int neighbor : m_topologyNeighbors[static_cast<size_t>(currentIndex)]) {
                if (neighbor < 0 || static_cast<unsigned int>(neighbor) >= pointCount || solveWeights[static_cast<size_t>(neighbor)] <= 1.0e-5) {
                    continue;
                }
                const double edgeDistance = (baseWorld[static_cast<size_t>(neighbor)] - baseWorld[static_cast<size_t>(currentIndex)]).length();
                if (edgeDistance <= 1.0e-8) {
                    continue;
                }
                const double nextDistance = currentDistance + edgeDistance;
                if (nextDistance > holdRadius || nextDistance >= distances[static_cast<size_t>(neighbor)]) {
                    continue;
                }
                distances[static_cast<size_t>(neighbor)] = nextDistance;
                queue.push({ nextDistance, neighbor });
            }
        }

        for (unsigned int i = 0; i < pointCount; ++i) {
            if (distances[static_cast<size_t>(i)] <= holdRadius) {
                boundaryHold[static_cast<size_t>(i)] = 0.08 * std::max(0.0, 1.0 - (distances[static_cast<size_t>(i)] / holdRadius));
            }
        }
    }

    for (unsigned int i = 0; i < pointCount; ++i) {
        if (weights[i] <= 1.0e-5) {
            m_positions[i] = baseWorld[i];
            m_velocities[i] = MVector();
        }
    }

    const std::vector<MVector> previousPositions = m_positions;
    const double gravityAcceleration = (gravity / 9.8) * fps * fps;
    const MVector gravityForce(0.0, -gravityAcceleration, 0.0);

    auto projectEdges = [&](const std::vector<Edge>& edges, double strength) {
        if (strength <= 1.0e-5) {
            return;
        }
        for (const Edge& edge : edges) {
            const size_t a = static_cast<size_t>(edge.a);
            const size_t b = static_cast<size_t>(edge.b);
            const double weightA = solveWeights[a];
            const double weightB = solveWeights[b];
            const double weightSum = weightA + weightB;
            if (weightSum <= 1.0e-5) {
                continue;
            }

            MVector delta = m_positions[b] - m_positions[a];
            const double length = delta.length();
            if (length <= 1.0e-8) {
                continue;
            }

            const MVector correction = delta * (((length - edge.restLength) / length) * strength);
            m_positions[a] += correction * (weightA / weightSum);
            m_positions[b] -= correction * (weightB / weightSum);
        }
    };

    auto applyBoundaryHold = [&]() {
        for (unsigned int i = 0; i < pointCount; ++i) {
            const double hold = boundaryHold[static_cast<size_t>(i)];
            if (hold <= 1.0e-5 || solveWeights[i] <= 1.0e-5) {
                continue;
            }
            m_positions[static_cast<size_t>(i)] += (baseWorld[i] - m_positions[static_cast<size_t>(i)]) * hold;
        }
    };

    const double stepDt = dt / static_cast<double>(substeps);
    const double stepDt2 = stepDt * stepDt;
    const double dampingStep = std::pow(damping, 1.0 / static_cast<double>(substeps));

    for (int stepIndex = 0; stepIndex < substeps; ++stepIndex) {
        const std::vector<MVector> stepPreviousPositions = m_positions;
        for (unsigned int i = 0; i < pointCount; ++i) {
            if (solveWeights[i] <= 1.0e-5) {
                continue;
            }

            MVector velocity = m_velocities[i] * dampingStep;
            const MVector externalForce = gravityForce + windForceAt(
                windFields,
                m_positions[static_cast<size_t>(i)],
                currentTime.as(MTime::uiUnit()),
                fps
            );
            m_positions[i] += (velocity * stepDt) + (externalForce * stepDt2);
        }
        for (int iterIndex = 0; iterIndex < iterations; ++iterIndex) {
            applyPinTargets(m_positions, m_velocities, pinTargets, baseWorld, pointCount);
            applyCollisions(m_positions, solveWeights, sphereColliders, cylinderColliders, collisionRadius, groundHeight);
            applyBoundaryHold();
            projectEdges(m_straightEdges, minStraight);
            projectEdges(m_springEdges, 1.0);
            applyCollisions(m_positions, solveWeights, sphereColliders, cylinderColliders, collisionRadius, groundHeight);
            applySegmentCollisions(m_positions, solveWeights, sphereColliders, cylinderColliders, collisionRadius);

            for (unsigned int i = 0; i < pointCount; ++i) {
                if (weights[i] <= 1.0e-5) {
                    m_positions[i] = baseWorld[i];
                }
            }
        }
        applyPinTargets(m_positions, m_velocities, pinTargets, baseWorld, pointCount);
        applyContactFriction(m_positions, stepPreviousPositions, solveWeights, sphereColliders, cylinderColliders, collisionRadius);
        applyCollisions(m_positions, solveWeights, sphereColliders, cylinderColliders, collisionRadius, groundHeight);

        for (unsigned int i = 0; i < pointCount; ++i) {
            if (solveWeights[i] <= 1.0e-5) {
                m_velocities[i] = MVector();
            } else {
                m_velocities[i] = (m_positions[i] - stepPreviousPositions[i]) / stepDt;
            }
        }
    }

    for (unsigned int i = 0; i < pointCount; ++i) {
        if (weights[i] <= 1.0e-5) {
            m_velocities[i] = MVector();
            continue;
        }
        m_positions[i] = baseWorld[i] + ((m_positions[i] - baseWorld[i]) * weights[i]);
        if (pinLocks[i] >= 0.999) {
            m_velocities[i] = MVector();
        } else {
            m_velocities[i] = (m_positions[i] - previousPositions[i]) / dt;
        }
    }
    const MMatrix inverseMat = mat.inverse();
    for (iter.reset(); !iter.isDone(); iter.next()) {
        const int index = iter.index();
        if (index < 0 || index >= static_cast<int>(pointCount)) {
            continue;
        }

        const double finalWeight = envelopeValue > 0.0f ? weights[static_cast<size_t>(index)] : 0.0;
        const MPoint baseLocal = baseLocalPoints[static_cast<unsigned int>(index)];
        const MPoint simLocal = MPoint(m_positions[static_cast<size_t>(index)]) * inverseMat;
        const MPoint outPoint = baseLocal + ((simLocal - baseLocal) * finalWeight);
        iter.setPosition(outPoint);
    }

    storeStateForCache(block);
    return MS::kSuccess;
}
