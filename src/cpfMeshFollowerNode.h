#pragma once

#define NOMINMAX

#include <maya/MPxNode.h>
#include <maya/MObject.h>
#include <maya/MString.h>
#include <maya/MTypeId.h>

class cpfMeshFollowerNode : public MPxNode
{
public:
    cpfMeshFollowerNode();
    ~cpfMeshFollowerNode() override;

    static void* creator();
    static MStatus initialize();

    MStatus compute(const MPlug& plug, MDataBlock& block) override;

    static MTypeId s_id;
    static MString s_typeName;

    static MObject s_inputMesh;
    static MObject s_inputMatrix;
    static MObject s_followerIndices;
    static MObject s_followerWeights;
    static MObject s_followerRestVectors;
    static MObject s_followerOffset;
    static MObject s_followerRestPosition;
    static MObject s_followerRotationOffset;
    static MObject s_followerRestRotation;
    static MObject s_followerRotationStrength;
    static MObject s_followerStrength;
    static MObject s_outputTranslateX;
    static MObject s_outputTranslateY;
    static MObject s_outputTranslateZ;
    static MObject s_outputRotateX;
    static MObject s_outputRotateY;
    static MObject s_outputRotateZ;
};
