#include "cpfMeshFollowerNode.h"

#include <maya/MArrayDataBuilder.h>
#include <maya/MArrayDataHandle.h>
#include <maya/MAngle.h>
#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MDoubleArray.h>
#include <maya/MFnDoubleArrayData.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MFnMatrixAttribute.h>
#include <maya/MFnMesh.h>
#include <maya/MFnNumericAttribute.h>
#include <maya/MFnTypedAttribute.h>
#include <maya/MFnUnitAttribute.h>
#include <maya/MGlobal.h>
#include <maya/MIntArray.h>
#include <maya/MMatrix.h>
#include <maya/MEulerRotation.h>
#include <maya/MPointArray.h>
#include <maya/MQuaternion.h>
#include <maya/MTransformationMatrix.h>
#include <maya/MVector.h>

#include <algorithm>
#include <cmath>

MTypeId cpfMeshFollowerNode::s_id(0x0012FD22);
MString cpfMeshFollowerNode::s_typeName("cloakSimV2FollowerNode");

MObject cpfMeshFollowerNode::s_inputMesh;
MObject cpfMeshFollowerNode::s_inputMatrix;
MObject cpfMeshFollowerNode::s_followerIndices;
MObject cpfMeshFollowerNode::s_followerWeights;
MObject cpfMeshFollowerNode::s_followerRestVectors;
MObject cpfMeshFollowerNode::s_followerOffset;
MObject cpfMeshFollowerNode::s_followerRestPosition;
MObject cpfMeshFollowerNode::s_followerRotationOffset;
MObject cpfMeshFollowerNode::s_followerRestRotation;
MObject cpfMeshFollowerNode::s_followerRotationStrength;
MObject cpfMeshFollowerNode::s_followerStrength;
MObject cpfMeshFollowerNode::s_outputTranslateX;
MObject cpfMeshFollowerNode::s_outputTranslateY;
MObject cpfMeshFollowerNode::s_outputTranslateZ;
MObject cpfMeshFollowerNode::s_outputRotateX;
MObject cpfMeshFollowerNode::s_outputRotateY;
MObject cpfMeshFollowerNode::s_outputRotateZ;

namespace
{
bool isOutputPlug(const MPlug& plug, const MObject* outputs, int outputCount)
{
    MObject attr = plug.attribute();
    for (int i = 0; i < outputCount; ++i) {
        if (attr == outputs[i]) {
            return true;
        }
    }
    if (plug.isElement()) {
        attr = plug.array().attribute();
        for (int i = 0; i < outputCount; ++i) {
            if (attr == outputs[i]) {
                return true;
            }
        }
    }
    return false;
}

double clamp01(double value)
{
    return std::max(0.0, std::min(1.0, value));
}

MVector safeNormal(const MVector& value, const MVector& fallback)
{
    const double length = value.length();
    if (length <= 1.0e-8) {
        return fallback;
    }
    return value / length;
}

MVector transformNormal(const MVector& normal, const MMatrix& matrix)
{
    return safeNormal(normal * matrix, MVector::yAxis);
}

MVector fallbackAxisForNormal(const MVector& normal)
{
    MVector axis = MVector::xAxis;
    if (std::fabs(axis * normal) > 0.95) {
        axis = MVector::zAxis;
    }
    return safeNormal(axis - (normal * (axis * normal)), MVector::xAxis);
}

MVector transformVector(const MVector& vector, const MMatrix& matrix)
{
    return safeNormal(vector * matrix, vector);
}

MVector tangentFromMeshAxes(const MMatrix& inputMatrix, const MVector& normal)
{
    const MVector axes[3] = {
        transformVector(MVector::xAxis, inputMatrix),
        transformVector(MVector::zAxis, inputMatrix),
        transformVector(MVector::yAxis, inputMatrix),
    };

    MVector best = MVector::zero;
    double bestLength = 0.0;
    for (const MVector& axis : axes) {
        MVector candidate = axis - (normal * (axis * normal));
        const double length = candidate.length();
        if (length > bestLength) {
            best = candidate;
            bestLength = length;
        }
    }
    return safeNormal(best, fallbackAxisForNormal(normal));
}

double shortestAngleDelta(double from, double to)
{
    constexpr double twoPi = 6.28318530717958647692;
    constexpr double pi = 3.14159265358979323846;
    double delta = std::fmod((to - from) + pi, twoPi);
    if (delta < 0.0) {
        delta += twoPi;
    }
    return delta - pi;
}

double blendAngle(double from, double to, double weight)
{
    return from + (shortestAngleDelta(from, to) * weight);
}

MVector tangentFromTopology(
    MFnMesh& meshFn,
    const MPointArray& localPoints,
    const MMatrix& inputMatrix,
    int centerIndex,
    const MVector& centerWorld,
    const MVector& normal)
{
    MStatus status;
    const int polygonCount = meshFn.numPolygons(&status);
    if (!status) {
        return fallbackAxisForNormal(normal);
    }

    for (int poly = 0; poly < polygonCount; ++poly) {
        MIntArray verts;
        status = meshFn.getPolygonVertices(poly, verts);
        if (!status) {
            continue;
        }
        for (unsigned int i = 0; i < verts.length(); ++i) {
            if (verts[i] != centerIndex) {
                continue;
            }
            const int prevIndex = verts[(i + verts.length() - 1) % verts.length()];
            const int nextIndex = verts[(i + 1) % verts.length()];
            int candidates[2] = {prevIndex, nextIndex};
            for (int candidateIndex : candidates) {
                if (candidateIndex < 0 || candidateIndex >= static_cast<int>(localPoints.length())) {
                    continue;
                }
                MVector candidate = MVector(localPoints[candidateIndex] * inputMatrix) - centerWorld;
                candidate = candidate - (normal * (candidate * normal));
                const double length = candidate.length();
                if (length > 1.0e-8) {
                    return candidate / length;
                }
            }
        }
    }
    return fallbackAxisForNormal(normal);
}

MVector surfaceNormalForVertex(MFnMesh& meshFn, int pointIndex, const MMatrix& inputMatrix)
{
    MVector normal = MVector::yAxis;
    MStatus status = meshFn.getVertexNormal(pointIndex, true, normal, MSpace::kObject);
    if (!status) {
        normal = MVector::yAxis;
    }
    return transformNormal(normal, inputMatrix);
}

MMatrix frameMatrixFromAxes(const MVector& xAxis, const MVector& yAxis, const MVector& zAxis)
{
    double matrixValues[4][4] = {
        {xAxis.x, xAxis.y, xAxis.z, 0.0},
        {yAxis.x, yAxis.y, yAxis.z, 0.0},
        {zAxis.x, zAxis.y, zAxis.z, 0.0},
        {0.0, 0.0, 0.0, 1.0},
    };
    return MMatrix(matrixValues);
}

MMatrix surfaceMatrix(
    MFnMesh& meshFn,
    const MPointArray& localPoints,
    const MMatrix& inputMatrix,
    const MIntArray& indices,
    const MDoubleArray& weights,
    const MVector& center)
{
    MVector normal = MVector::zero;
    MVector tangent = MVector::zero;
    double totalWeight = 0.0;
    int centerIndex = indices.length() > 0 ? indices[0] : 0;

    for (unsigned int i = 0; i < indices.length(); ++i) {
        const int pointIndex = indices[i];
        if (pointIndex < 0 || pointIndex >= static_cast<int>(localPoints.length())) {
            continue;
        }
        double weight = 1.0;
        if (weights.length() == indices.length()) {
            weight = std::max(0.0, weights[i]);
        }
        if (weight <= 1.0e-8) {
            continue;
        }
        normal += surfaceNormalForVertex(meshFn, pointIndex, inputMatrix) * weight;
        totalWeight += weight;
    }

    normal = safeNormal(normal, MVector::yAxis);
    tangent = tangentFromTopology(meshFn, localPoints, inputMatrix, centerIndex, center, normal);
    tangent = tangent - (normal * (tangent * normal));
    tangent = safeNormal(tangent, fallbackAxisForNormal(normal));

    MVector zAxis = tangent ^ normal;
    zAxis = safeNormal(zAxis, MVector::zAxis);
    MVector xAxis = normal ^ zAxis;
    xAxis = safeNormal(xAxis, tangent);

    return frameMatrixFromAxes(xAxis, normal, zAxis);
}

MVector surfaceEuler(
    MFnMesh& meshFn,
    const MPointArray& localPoints,
    const MMatrix& inputMatrix,
    const MIntArray& indices,
    const MDoubleArray& weights,
    const MVector& center)
{
    MTransformationMatrix transform(surfaceMatrix(meshFn, localPoints, inputMatrix, indices, weights, center));
    const MEulerRotation euler = transform.eulerRotation();
    return MVector(euler.x, euler.y, euler.z);
}

MVector matrixEuler(const MMatrix& matrix)
{
    MTransformationMatrix transform(matrix);
    const MEulerRotation euler = transform.eulerRotation();
    return MVector(euler.x, euler.y, euler.z);
}

MVector frameEulerFromAxes(const MVector& xAxis, const MVector& yAxis, const MVector& zAxis)
{
    MTransformationMatrix transform(frameMatrixFromAxes(xAxis, yAxis, zAxis));
    const MEulerRotation euler = transform.eulerRotation();
    return MVector(euler.x, euler.y, euler.z);
}

bool buildFrameFromVectors(
    const MDoubleArray& weights,
    const MVector* restVectors,
    const MVector* currentVectors,
    unsigned int count,
    MVector& restEuler,
    MVector& currentEuler)
{
    if (count < 3) {
        return false;
    }

    unsigned int primary = 0;
    double primaryScore = 0.0;
    for (unsigned int i = 0; i < count; ++i) {
        const double weight = weights.length() == count ? std::max(0.0, weights[i]) : 1.0;
        const double score = restVectors[i].length() * weight;
        if (score > primaryScore) {
            primary = i;
            primaryScore = score;
        }
    }
    if (primaryScore <= 1.0e-8) {
        return false;
    }

    const MVector restX = safeNormal(restVectors[primary], MVector::xAxis);
    const MVector currentX = safeNormal(currentVectors[primary], MVector::xAxis);

    unsigned int secondary = primary;
    double secondaryScore = 0.0;
    for (unsigned int i = 0; i < count; ++i) {
        if (i == primary) {
            continue;
        }
        const double weight = weights.length() == count ? std::max(0.0, weights[i]) : 1.0;
        const double score = (restX ^ restVectors[i]).length() * weight;
        if (score > secondaryScore) {
            secondary = i;
            secondaryScore = score;
        }
    }
    if (secondary == primary || secondaryScore <= 1.0e-8) {
        return false;
    }

    MVector restZ = safeNormal(restX ^ restVectors[secondary], MVector::zAxis);
    MVector restY = safeNormal(restZ ^ restX, MVector::yAxis);
    MVector currentZ = safeNormal(currentX ^ currentVectors[secondary], restZ);
    MVector currentY = safeNormal(currentZ ^ currentX, restY);

    restEuler = frameEulerFromAxes(restX, restY, restZ);
    currentEuler = frameEulerFromAxes(currentX, currentY, currentZ);
    return true;
}

MVector shapeDeltaEuler(
    const MPointArray& localPoints,
    const MMatrix& inputMatrix,
    const MIntArray& indices,
    const MDoubleArray& weights,
    const MDoubleArray& restVectorData,
    const MVector& currentCenter)
{
    const unsigned int count = indices.length();
    if (count < 3 || restVectorData.length() != count * 3) {
        return MVector::zero;
    }

    MVector* restVectors = new MVector[count];
    MVector* currentVectors = new MVector[count];
    for (unsigned int i = 0; i < count; ++i) {
        const int pointIndex = indices[i];
        restVectors[i] = MVector(restVectorData[i * 3], restVectorData[(i * 3) + 1], restVectorData[(i * 3) + 2]);
        if (pointIndex < 0 || pointIndex >= static_cast<int>(localPoints.length())) {
            currentVectors[i] = MVector::zero;
        } else {
            currentVectors[i] = MVector(localPoints[pointIndex] * inputMatrix) - currentCenter;
        }
    }

    MVector restEuler = MVector::zero;
    MVector currentEuler = MVector::zero;
    const bool ok = buildFrameFromVectors(weights, restVectors, currentVectors, count, restEuler, currentEuler);
    delete[] restVectors;
    delete[] currentVectors;
    if (!ok) {
        return MVector::zero;
    }

    return MVector(
        shortestAngleDelta(restEuler.x, currentEuler.x),
        shortestAngleDelta(restEuler.y, currentEuler.y),
        shortestAngleDelta(restEuler.z, currentEuler.z)
    );
}

bool shapeTargetEuler(
    const MPointArray& localPoints,
    const MMatrix& inputMatrix,
    const MIntArray& indices,
    const MDoubleArray& weights,
    const MDoubleArray& restVectorData,
    const MVector& currentCenter,
    const MVector& restRotation,
    MVector& outEuler)
{
    const unsigned int count = indices.length();
    if (count < 3 || restVectorData.length() != count * 3) {
        return false;
    }

    double sxx = 0.0, sxy = 0.0, sxz = 0.0;
    double syx = 0.0, syy = 0.0, syz = 0.0;
    double szx = 0.0, szy = 0.0, szz = 0.0;
    double total = 0.0;
    for (unsigned int i = 0; i < count; ++i) {
        const int pointIndex = indices[i];
        if (pointIndex < 0 || pointIndex >= static_cast<int>(localPoints.length())) {
            continue;
        }
        const double weight = weights.length() == count ? std::max(0.0, weights[i]) : 1.0;
        if (weight <= 1.0e-8) {
            continue;
        }
        const MVector rest(
            restVectorData[i * 3],
            restVectorData[(i * 3) + 1],
            restVectorData[(i * 3) + 2]
        );
        const MVector current = MVector(localPoints[pointIndex] * inputMatrix) - currentCenter;
        if (rest.length() <= 1.0e-8 || current.length() <= 1.0e-8) {
            continue;
        }

        sxx += weight * rest.x * current.x;
        sxy += weight * rest.x * current.y;
        sxz += weight * rest.x * current.z;
        syx += weight * rest.y * current.x;
        syy += weight * rest.y * current.y;
        syz += weight * rest.y * current.z;
        szx += weight * rest.z * current.x;
        szy += weight * rest.z * current.y;
        szz += weight * rest.z * current.z;
        total += weight;
    }
    if (total <= 1.0e-8) {
        return false;
    }

    const double trace = sxx + syy + szz;
    double n[4][4] = {
        {trace, syz - szy, szx - sxz, sxy - syx},
        {syz - szy, sxx - syy - szz, sxy + syx, szx + sxz},
        {szx - sxz, sxy + syx, -sxx + syy - szz, syz + szy},
        {sxy - syx, szx + sxz, syz + szy, -sxx - syy + szz},
    };

    double q[4] = {1.0, 0.0, 0.0, 0.0};
    for (int iter = 0; iter < 24; ++iter) {
        double nq[4] = {0.0, 0.0, 0.0, 0.0};
        for (int row = 0; row < 4; ++row) {
            for (int col = 0; col < 4; ++col) {
                nq[row] += n[row][col] * q[col];
            }
        }
        const double len = std::sqrt((nq[0] * nq[0]) + (nq[1] * nq[1]) + (nq[2] * nq[2]) + (nq[3] * nq[3]));
        if (len <= 1.0e-12) {
            return false;
        }
        for (int i = 0; i < 4; ++i) {
            q[i] = nq[i] / len;
        }
    }
    if (q[0] < 0.0) {
        for (double& value : q) {
            value = -value;
        }
    }

    MQuaternion delta(q[1], q[2], q[3], q[0]);
    delta.normalizeIt();
    MEulerRotation restEuler(restRotation.x, restRotation.y, restRotation.z);
    MQuaternion restQuat = restEuler.asQuaternion();
    MQuaternion targetQuat = delta * restQuat;
    targetQuat.normalizeIt();
    const MEulerRotation euler = targetQuat.asEulerRotation();
    outEuler = MVector(euler.x, euler.y, euler.z);
    return true;
}

MVector readVectorArrayElement(MDataBlock& block, const MObject& attr, unsigned int logicalIndex, const MVector& fallback)
{
    MStatus status;
    MArrayDataHandle arrayHandle = block.inputArrayValue(attr, &status);
    if (!status) {
        return fallback;
    }
    status = arrayHandle.jumpToElement(logicalIndex);
    if (!status) {
        return fallback;
    }
    MDataHandle handle = arrayHandle.inputValue(&status);
    if (!status) {
        return fallback;
    }
    const double* values = handle.asDouble3();
    if (!values) {
        return fallback;
    }
    return MVector(values[0], values[1], values[2]);
}

MVector readVectorArrayPlug(const MObject& nodeObject, const MObject& attr, unsigned int logicalIndex, const MVector& fallback)
{
    MStatus status;
    MPlug arrayPlug(nodeObject, attr);
    MPlug elementPlug = arrayPlug.elementByLogicalIndex(logicalIndex, &status);
    if (!status) {
        return fallback;
    }

    double values[3] = {fallback.x, fallback.y, fallback.z};
    for (unsigned int i = 0; i < 3; ++i) {
        MPlug childPlug = elementPlug.child(i, &status);
        if (!status) {
            return fallback;
        }
        status = childPlug.getValue(values[i]);
        if (!status) {
            return fallback;
        }
    }
    return MVector(values[0], values[1], values[2]);
}

double readDoubleArrayElement(MDataBlock& block, const MObject& attr, unsigned int logicalIndex, double fallback)
{
    MStatus status;
    MArrayDataHandle arrayHandle = block.inputArrayValue(attr, &status);
    if (!status) {
        return fallback;
    }
    status = arrayHandle.jumpToElement(logicalIndex);
    if (!status) {
        return fallback;
    }
    return arrayHandle.inputValue(&status).asDouble();
}

double readDoubleArrayPlug(const MObject& nodeObject, const MObject& attr, unsigned int logicalIndex, double fallback)
{
    MStatus status;
    MPlug arrayPlug(nodeObject, attr);
    MPlug elementPlug = arrayPlug.elementByLogicalIndex(logicalIndex, &status);
    if (!status) {
        return fallback;
    }
    double value = fallback;
    status = elementPlug.getValue(value);
    if (!status) {
        return fallback;
    }
    return value;
}

MDoubleArray readDoubleDataArray(MDataBlock& block, const MObject& attr, unsigned int logicalIndex)
{
    MDoubleArray out;
    MStatus status;
    MArrayDataHandle arrayHandle = block.inputArrayValue(attr, &status);
    if (!status) {
        return out;
    }
    status = arrayHandle.jumpToElement(logicalIndex);
    if (!status) {
        return out;
    }
    MObject dataObj = arrayHandle.inputValue(&status).data();
    if (!status || dataObj.isNull()) {
        return out;
    }
    MFnDoubleArrayData data(dataObj, &status);
    if (!status) {
        return out;
    }
    return data.array(&status);
}

MIntArray readIntDataArray(MDataBlock& block, const MObject& attr, unsigned int logicalIndex)
{
    MIntArray out;
    MStatus status;
    MArrayDataHandle arrayHandle = block.inputArrayValue(attr, &status);
    if (!status) {
        return out;
    }
    status = arrayHandle.jumpToElement(logicalIndex);
    if (!status) {
        return out;
    }
    MObject dataObj = arrayHandle.inputValue(&status).data();
    if (!status || dataObj.isNull()) {
        return out;
    }
    MFnIntArrayData data(dataObj, &status);
    if (!status) {
        return out;
    }
    return data.array(&status);
}
}

cpfMeshFollowerNode::cpfMeshFollowerNode() = default;
cpfMeshFollowerNode::~cpfMeshFollowerNode() = default;

void* cpfMeshFollowerNode::creator()
{
    return new cpfMeshFollowerNode();
}

MStatus cpfMeshFollowerNode::initialize()
{
    MFnTypedAttribute tAttr;
    MFnMatrixAttribute mAttr;
    MFnNumericAttribute nAttr;
    MFnUnitAttribute uAttr;

    s_inputMesh = tAttr.create("inputMesh", "im", MFnData::kMesh);
    tAttr.setKeyable(false);
    tAttr.setHidden(true);

    s_inputMatrix = mAttr.create("inputMatrix", "imat");
    mAttr.setKeyable(false);
    mAttr.setHidden(true);

    s_followerIndices = tAttr.create("followerIndices", "find", MFnData::kIntArray);
    tAttr.setArray(true);
    tAttr.setUsesArrayDataBuilder(true);
    tAttr.setKeyable(false);
    tAttr.setHidden(true);
    tAttr.setStorable(true);

    s_followerWeights = tAttr.create("followerWeights", "fwgt", MFnData::kDoubleArray);
    tAttr.setArray(true);
    tAttr.setUsesArrayDataBuilder(true);
    tAttr.setKeyable(false);
    tAttr.setHidden(true);
    tAttr.setStorable(true);

    s_followerRestVectors = tAttr.create("followerRestVectors", "frvec", MFnData::kDoubleArray);
    tAttr.setArray(true);
    tAttr.setUsesArrayDataBuilder(true);
    tAttr.setKeyable(false);
    tAttr.setHidden(true);
    tAttr.setStorable(true);

    s_followerOffset = nAttr.createPoint("followerOffset", "foff");
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setStorable(true);

    s_followerRestPosition = nAttr.createPoint("followerRestPosition", "frp");
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setStorable(true);

    s_followerRotationOffset = nAttr.createPoint("followerRotationOffset", "froff");
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setStorable(true);

    s_followerRestRotation = nAttr.createPoint("followerRestRotation", "frrot");
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setStorable(true);

    s_followerRotationStrength = nAttr.create("followerRotationStrength", "frstr", MFnNumericData::kDouble, 1.0);
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setStorable(true);
    nAttr.setMin(0.0);
    nAttr.setMax(1.0);

    s_followerStrength = nAttr.create("followerStrength", "fstr", MFnNumericData::kDouble, 1.0);
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(true);
    nAttr.setStorable(true);
    nAttr.setMin(0.0);
    nAttr.setMax(1.0);

    s_outputTranslateX = nAttr.create("outputTranslateX", "otx", MFnNumericData::kDouble, 0.0);
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(false);
    nAttr.setWritable(false);
    nAttr.setStorable(false);

    s_outputTranslateY = nAttr.create("outputTranslateY", "oty", MFnNumericData::kDouble, 0.0);
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(false);
    nAttr.setWritable(false);
    nAttr.setStorable(false);

    s_outputTranslateZ = nAttr.create("outputTranslateZ", "otz", MFnNumericData::kDouble, 0.0);
    nAttr.setArray(true);
    nAttr.setUsesArrayDataBuilder(true);
    nAttr.setKeyable(false);
    nAttr.setHidden(false);
    nAttr.setWritable(false);
    nAttr.setStorable(false);

    s_outputRotateX = uAttr.create("outputRotateX", "orx", MFnUnitAttribute::kAngle, 0.0);
    uAttr.setArray(true);
    uAttr.setUsesArrayDataBuilder(true);
    uAttr.setKeyable(false);
    uAttr.setHidden(false);
    uAttr.setWritable(false);
    uAttr.setStorable(false);

    s_outputRotateY = uAttr.create("outputRotateY", "ory", MFnUnitAttribute::kAngle, 0.0);
    uAttr.setArray(true);
    uAttr.setUsesArrayDataBuilder(true);
    uAttr.setKeyable(false);
    uAttr.setHidden(false);
    uAttr.setWritable(false);
    uAttr.setStorable(false);

    s_outputRotateZ = uAttr.create("outputRotateZ", "orz", MFnUnitAttribute::kAngle, 0.0);
    uAttr.setArray(true);
    uAttr.setUsesArrayDataBuilder(true);
    uAttr.setKeyable(false);
    uAttr.setHidden(false);
    uAttr.setWritable(false);
    uAttr.setStorable(false);

    addAttribute(s_inputMesh);
    addAttribute(s_inputMatrix);
    addAttribute(s_followerIndices);
    addAttribute(s_followerWeights);
    addAttribute(s_followerRestVectors);
    addAttribute(s_followerOffset);
    addAttribute(s_followerRestPosition);
    addAttribute(s_followerRotationOffset);
    addAttribute(s_followerRestRotation);
    addAttribute(s_followerRotationStrength);
    addAttribute(s_followerStrength);
    addAttribute(s_outputTranslateX);
    addAttribute(s_outputTranslateY);
    addAttribute(s_outputTranslateZ);
    addAttribute(s_outputRotateX);
    addAttribute(s_outputRotateY);
    addAttribute(s_outputRotateZ);

    MObject outputAttrs[6] = {
        s_outputTranslateX, s_outputTranslateY, s_outputTranslateZ,
        s_outputRotateX, s_outputRotateY, s_outputRotateZ,
    };
    for (const MObject& outputAttr : outputAttrs) {
        attributeAffects(s_inputMesh, outputAttr);
        attributeAffects(s_inputMatrix, outputAttr);
        attributeAffects(s_followerIndices, outputAttr);
        attributeAffects(s_followerWeights, outputAttr);
        attributeAffects(s_followerRestVectors, outputAttr);
        attributeAffects(s_followerOffset, outputAttr);
        attributeAffects(s_followerRestPosition, outputAttr);
        attributeAffects(s_followerRotationOffset, outputAttr);
        attributeAffects(s_followerRestRotation, outputAttr);
        attributeAffects(s_followerRotationStrength, outputAttr);
        attributeAffects(s_followerStrength, outputAttr);
    }

    return MS::kSuccess;
}

MStatus cpfMeshFollowerNode::compute(const MPlug& plug, MDataBlock& block)
{
    MObject outputAttrs[6] = {
        s_outputTranslateX, s_outputTranslateY, s_outputTranslateZ,
        s_outputRotateX, s_outputRotateY, s_outputRotateZ,
    };
    if (!isOutputPlug(plug, outputAttrs, 6)) {
        return MS::kUnknownParameter;
    }

    MStatus status;
    MObject meshObj = block.inputValue(s_inputMesh, &status).asMesh();
    if (!status || meshObj.isNull()) {
        return MS::kSuccess;
    }

    MFnMesh meshFn(meshObj, &status);
    if (!status) {
        return status;
    }

    MPointArray localPoints;
    status = meshFn.getPoints(localPoints, MSpace::kObject);
    if (!status) {
        return status;
    }

    const MMatrix inputMatrix = block.inputValue(s_inputMatrix, &status).asMatrix();
    if (!status) {
        return status;
    }

    MArrayDataHandle indexArray = block.inputArrayValue(s_followerIndices, &status);
    if (!status) {
        return MS::kSuccess;
    }

    MArrayDataHandle outXArray = block.outputArrayValue(s_outputTranslateX, &status);
    if (!status) {
        return status;
    }
    MArrayDataBuilder builderX = outXArray.builder(&status);
    if (!status) {
        return status;
    }
    MArrayDataHandle outYArray = block.outputArrayValue(s_outputTranslateY, &status);
    if (!status) {
        return status;
    }
    MArrayDataBuilder builderY = outYArray.builder(&status);
    if (!status) {
        return status;
    }
    MArrayDataHandle outZArray = block.outputArrayValue(s_outputTranslateZ, &status);
    if (!status) {
        return status;
    }
    MArrayDataBuilder builderZ = outZArray.builder(&status);
    if (!status) {
        return status;
    }
    MArrayDataHandle outRXArray = block.outputArrayValue(s_outputRotateX, &status);
    if (!status) {
        return status;
    }
    MArrayDataBuilder builderRX = outRXArray.builder(&status);
    if (!status) {
        return status;
    }
    MArrayDataHandle outRYArray = block.outputArrayValue(s_outputRotateY, &status);
    if (!status) {
        return status;
    }
    MArrayDataBuilder builderRY = outRYArray.builder(&status);
    if (!status) {
        return status;
    }
    MArrayDataHandle outRZArray = block.outputArrayValue(s_outputRotateZ, &status);
    if (!status) {
        return status;
    }
    MArrayDataBuilder builderRZ = outRZArray.builder(&status);
    if (!status) {
        return status;
    }

    const unsigned int elementCount = indexArray.elementCount(&status);
    for (unsigned int element = 0; element < elementCount; ++element) {
        MDataHandle indexHandle = indexArray.inputValue(&status);
        if (!status) {
            break;
        }
        const unsigned int logicalIndex = indexArray.elementIndex(&status);
        if (!status) {
            break;
        }

        MObject indexDataObj = indexHandle.data();
        MFnIntArrayData indexData(indexDataObj, &status);
        if (!status) {
            indexArray.next();
            continue;
        }
        MIntArray indices = indexData.array(&status);
        if (!status || indices.length() == 0) {
            indexArray.next();
            continue;
        }

        MDoubleArray weights = readDoubleDataArray(block, s_followerWeights, logicalIndex);
        MDoubleArray restVectors = readDoubleDataArray(block, s_followerRestVectors, logicalIndex);
        const MObject nodeObject = thisMObject();
        const MVector offset = readVectorArrayPlug(nodeObject, s_followerOffset, logicalIndex, MVector::zero);
        const MVector restPosition = readVectorArrayPlug(nodeObject, s_followerRestPosition, logicalIndex, MVector::zero);
        const MVector rotationOffset = readVectorArrayPlug(nodeObject, s_followerRotationOffset, logicalIndex, MVector::zero);
        const MVector restRotation = readVectorArrayPlug(nodeObject, s_followerRestRotation, logicalIndex, MVector::zero);
        const double rotationStrength = clamp01(readDoubleArrayPlug(nodeObject, s_followerRotationStrength, logicalIndex, 1.0));
        const double strength = clamp01(readDoubleArrayPlug(nodeObject, s_followerStrength, logicalIndex, 1.0));

        MVector center(0.0, 0.0, 0.0);
        double totalWeight = 0.0;
        for (unsigned int i = 0; i < indices.length(); ++i) {
            const int pointIndex = indices[i];
            if (pointIndex < 0 || pointIndex >= static_cast<int>(localPoints.length())) {
                continue;
            }
            double weight = 1.0;
            if (weights.length() == indices.length()) {
                weight = std::max(0.0, weights[i]);
            }
            if (weight <= 1.0e-8) {
                continue;
            }
            center += MVector(localPoints[pointIndex] * inputMatrix) * weight;
            totalWeight += weight;
        }

        if (totalWeight <= 1.0e-8) {
            indexArray.next();
            continue;
        }

        center /= totalWeight;
        const MVector target = center + offset;
        const MVector finalPosition = restPosition + ((target - restPosition) * strength);
        const MMatrix currentFrame = surfaceMatrix(meshFn, localPoints, inputMatrix, indices, weights, center);
        const MMatrix restFrame = MEulerRotation(
            rotationOffset.x,
            rotationOffset.y,
            rotationOffset.z).asMatrix();
        const MMatrix restRotationMatrix = MEulerRotation(
            restRotation.x,
            restRotation.y,
            restRotation.z).asMatrix();
        const MMatrix targetMatrix = restRotationMatrix * restFrame.inverse() * currentFrame;
        const MEulerRotation targetEuler = MTransformationMatrix(targetMatrix).eulerRotation();
        const MVector targetRotation(targetEuler.x, targetEuler.y, targetEuler.z);
        const MVector finalRotation(
            blendAngle(restRotation.x, targetRotation.x, rotationStrength),
            blendAngle(restRotation.y, targetRotation.y, rotationStrength),
            blendAngle(restRotation.z, targetRotation.z, rotationStrength)
        );

        MDataHandle outXHandle = builderX.addElement(logicalIndex, &status);
        if (status) {
            outXHandle.setDouble(finalPosition.x);
        }
        MDataHandle outYHandle = builderY.addElement(logicalIndex, &status);
        if (status) {
            outYHandle.setDouble(finalPosition.y);
        }
        MDataHandle outZHandle = builderZ.addElement(logicalIndex, &status);
        if (status) {
            outZHandle.setDouble(finalPosition.z);
        }
        MDataHandle outRXHandle = builderRX.addElement(logicalIndex, &status);
        if (status) {
            outRXHandle.setMAngle(MAngle(finalRotation.x));
        }
        MDataHandle outRYHandle = builderRY.addElement(logicalIndex, &status);
        if (status) {
            outRYHandle.setMAngle(MAngle(finalRotation.y));
        }
        MDataHandle outRZHandle = builderRZ.addElement(logicalIndex, &status);
        if (status) {
            outRZHandle.setMAngle(MAngle(finalRotation.z));
        }

        indexArray.next();
    }

    status = outXArray.set(builderX);
    if (!status) {
        return status;
    }
    status = outYArray.set(builderY);
    if (!status) {
        return status;
    }
    status = outZArray.set(builderZ);
    if (!status) {
        return status;
    }
    status = outRXArray.set(builderRX);
    if (!status) {
        return status;
    }
    status = outRYArray.set(builderRY);
    if (!status) {
        return status;
    }
    status = outRZArray.set(builderRZ);
    if (!status) {
        return status;
    }
    outXArray.setAllClean();
    outYArray.setAllClean();
    outZArray.setAllClean();
    outRXArray.setAllClean();
    outRYArray.setAllClean();
    outRZArray.setAllClean();
    return MS::kSuccess;
}
