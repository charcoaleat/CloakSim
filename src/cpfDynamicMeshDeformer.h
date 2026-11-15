#pragma once

#define NOMINMAX

#include <maya/MPxDeformerNode.h>
#include <maya/MTypeId.h>
#include <maya/MObject.h>
#include <maya/MMatrix.h>
#include <maya/MVector.h>
#include <maya/MPoint.h>
#include <maya/MQuaternion.h>
#include <maya/MCacheSchema.h>
#include <maya/MEvaluationNode.h>
#include <maya/MNodeCacheDisablingInfo.h>
#include <maya/MNodeCacheSetupInfo.h>
#include <maya/MTimeRange.h>

#include <vector>

class cpfDynamicMeshDeformer : public MPxDeformerNode
{
public:
    cpfDynamicMeshDeformer();
    ~cpfDynamicMeshDeformer() override;

    static void* creator();
    static MStatus initialize();

    SchedulingType schedulingType() const override;
    void getCacheSetup(
        const MEvaluationNode& evalNode,
        MNodeCacheDisablingInfo& disablingInfo,
        MNodeCacheSetupInfo& cacheSetupInfo,
        MObjectArray& monitoredAttributes) const override;
    void configCache(const MEvaluationNode& evalNode, MCacheSchema& cacheSchema) const override;
    MTimeRange transformInvalidationRange(const MPlug& source, const MTimeRange& input) const override;

    MStatus deform(
        MDataBlock& block,
        MItGeometry& iter,
        const MMatrix& mat,
        unsigned int multiIndex) override;

    static MTypeId s_id;
    static MString s_typeName;

    static MObject s_resetTime;
    static MObject s_time;
    static MObject s_fps;

    static MObject s_gravity;
    static MObject s_damping;
    static MObject s_minStraight;
    static MObject s_iterations;
    static MObject s_substeps;
    static MObject s_collisionRadius;
    static MObject s_groundHeight;

    static MObject s_sphereCollider;
    static MObject s_sphereColMatrix;
    static MObject s_sphereColRadius;
    static MObject s_sphereColFriction;

    static MObject s_cylinderCollider;
    static MObject s_cylinderColMatrix;
    static MObject s_cylinderColFriction;

    static MObject s_windField;
    static MObject s_windMatrix;
    static MObject s_windEnable;
    static MObject s_windFactor;
    static MObject s_windEnableTurbulence;
    static MObject s_windTurbulenceSeed;
    static MObject s_windTurbulenceStrength;
    static MObject s_windTurbulenceVectorChangeScale;
    static MObject s_windTurbulenceVectorChangeMax;

    static MObject s_pinTarget;
    static MObject s_pinTargetIndex;
    static MObject s_pinTargetMatrix;
    static MObject s_pinTargetRestMatrix;
    static MObject s_pinTargetUseRestMatrix;
    static MObject s_pinTargetStrength;
    static MObject s_pinTargetSmooth;
    static MObject s_pinTargetWeights;
    static MObject s_simPositions;
    static MObject s_simVelocities;

private:
    struct Edge
    {
        int a = 0;
        int b = 0;
        double restLength = 0.0;
    };

    struct SphereCollider
    {
        MVector center;
        double radius = 0.0;
        double friction = 0.0;
    };

    struct CylinderCollider
    {
        MVector a;
        MVector b;
        double radius = 0.0;
        double friction = 0.0;
    };

    struct WindField
    {
        MVector direction;
        bool enable = false;
        double factor = 0.0;
        bool enableTurbulence = false;
        int turbulenceSeed = 0;
        double turbulenceStrength = 0.0;
        double turbulenceVectorChangeScale = 0.05;
        double turbulenceVectorChangeMax = 0.1;
    };

    struct PinTarget
    {
        int index = -1;
        MMatrix matrix;
        MMatrix restInverseMatrix;
        MVector position;
        MQuaternion rotation;
        bool useRestMatrix = false;
        double strength = 1.0;
        double smooth = 0.0;
        std::vector<double> weights;
    };

    enum class GeometryKind
    {
        Unknown = 0,
        Mesh,
        Curve,
    };

    bool extractInputGeometry(MDataBlock& block, unsigned int multiIndex, MObject& geomObj, GeometryKind& kind) const;
    bool rebuildState(const MObject& geomObj, const std::vector<MVector>& baseWorld, GeometryKind kind);
    void readSphereColliders(MDataBlock& block, std::vector<SphereCollider>& colliders) const;
    void readCylinderColliders(MDataBlock& block, std::vector<CylinderCollider>& colliders) const;
    void readWindFields(MDataBlock& block, std::vector<WindField>& winds) const;
    void readPinTargets(MDataBlock& block, std::vector<PinTarget>& pins) const;
    void computePinInfluences(
        const PinTarget& pin,
        const std::vector<MVector>& baseWorld,
        size_t pointCount,
        std::vector<double>& influences) const;
    void applyPinTargets(
        std::vector<MVector>& positions,
        std::vector<MVector>& velocities,
        const std::vector<PinTarget>& pins,
        const std::vector<MVector>& baseWorld,
        size_t pointCount) const;
    void applyCollisions(
        std::vector<MVector>& positions,
        const std::vector<double>& weights,
        const std::vector<SphereCollider>& sphereColliders,
        const std::vector<CylinderCollider>& cylinderColliders,
        double collisionRadius,
        double groundHeight) const;
    void applySegmentCollisions(
        std::vector<MVector>& positions,
        const std::vector<double>& weights,
        const std::vector<SphereCollider>& sphereColliders,
        const std::vector<CylinderCollider>& cylinderColliders,
        double collisionRadius) const;
    void applyContactFriction(
        std::vector<MVector>& positions,
        const std::vector<MVector>& previousPositions,
        const std::vector<double>& weights,
        const std::vector<SphereCollider>& sphereColliders,
        const std::vector<CylinderCollider>& cylinderColliders,
        double collisionRadius) const;
    MVector cylinderCollisionCorrection(
        const MVector& point,
        const CylinderCollider& collider,
        double minDistance) const;
    bool cylinderContactNormal(
        const MVector& point,
        const CylinderCollider& collider,
        double minDistance,
        MVector& normal) const;
    MVector windForceAt(
        const std::vector<WindField>& winds,
        const MVector& point,
        double frame,
        double fps) const;
    bool restoreStateFromCache(MDataBlock& block, size_t pointCount);
    void storeStateForCache(MDataBlock& block) const;

    bool m_initialized = false;
    GeometryKind m_geometryKind = GeometryKind::Unknown;
    unsigned int m_multiIndex = 0;
    int m_vertexCount = 0;
    int m_edgeCount = 0;
    int m_polygonCount = 0;
    std::vector<Edge> m_springEdges;
    std::vector<Edge> m_straightEdges;
    std::vector<std::vector<int>> m_topologyNeighbors;
    std::vector<MVector> m_positions;
    std::vector<MVector> m_velocities;
};
