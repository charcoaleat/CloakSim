$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$ScriptDir = Join-Path $RepoDir "build"
$SrcDir = Join-Path $RepoDir "src"
$BuildDir = $ScriptDir
$PackageDir = Join-Path $RepoDir "package"
$OutFile = Join-Path $BuildDir "cloakSimV2Dynamic.mll"
$VsWhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"

New-Item -ItemType Directory -Force -Path $PackageDir | Out-Null

function Find-MayaRoot {
    if ($env:MAYA_LOCATION -and (Test-Path (Join-Path $env:MAYA_LOCATION "include\maya\MPxDeformerNode.h"))) {
        return $env:MAYA_LOCATION
    }

    $candidate = "C:\Program Files\Autodesk\Maya2026"
    if (Test-Path (Join-Path $candidate "include\maya\MPxDeformerNode.h")) {
        return $candidate
    }

    $roots = Get-ChildItem "C:\Program Files\Autodesk" -Directory -Filter "Maya*" -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending
    foreach ($root in $roots) {
        if (Test-Path (Join-Path $root.FullName "include\maya\MPxDeformerNode.h")) {
            return $root.FullName
        }
    }

    throw "Could not find a Maya install with devkit headers. Set MAYA_LOCATION first."
}

function Find-VcVars {
    if (Test-Path $VsWhere) {
        $vsInstall = & $VsWhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if ($vsInstall) {
            $vcVars = Join-Path $vsInstall "VC\Auxiliary\Build\vcvars64.bat"
            if (Test-Path $vcVars) {
                return $vcVars
            }
        }
    }
    throw "Could not find Visual Studio C++ build tools."
}

$MayaRoot = Find-MayaRoot
$VcVars = Find-VcVars

$Include = Join-Path $MayaRoot "include"
$Lib = Join-Path $MayaRoot "lib"
$NodeSrc = Join-Path $SrcDir "cpfDynamicMeshDeformer.cpp"
$FollowerSrc = Join-Path $SrcDir "cpfMeshFollowerNode.cpp"
$PluginSrc = Join-Path $SrcDir "pluginMain.cpp"
$NodeObj = Join-Path $BuildDir "cpfDynamicMeshDeformer.obj"
$FollowerObj = Join-Path $BuildDir "cpfMeshFollowerNode.obj"
$PluginObj = Join-Path $BuildDir "pluginMain.obj"
$ImportLib = Join-Path $BuildDir "cpfDynamicMesh.lib"

$Cmd = @(
    "call `"$VcVars`"",
    "cl /nologo /EHsc /O2 /MT /DNT_PLUGIN /I`"$Include`" /Fo$NodeObj /c `"$NodeSrc`"",
    "cl /nologo /EHsc /O2 /MT /DNT_PLUGIN /I`"$Include`" /Fo$FollowerObj /c `"$FollowerSrc`"",
    "cl /nologo /EHsc /O2 /MT /DNT_PLUGIN /I`"$Include`" /Fo$PluginObj /c `"$PluginSrc`"",
    "link /NOLOGO /DLL /LIBPATH:`"$Lib`" Foundation.lib OpenMaya.lib OpenMayaAnim.lib $NodeObj $FollowerObj $PluginObj /OUT:$OutFile /IMPLIB:$ImportLib"
) -join " && "
$CmdFile = Join-Path $ScriptDir "_build_cpf_dynamic_mesh.cmd"
Set-Content -LiteralPath $CmdFile -Encoding ASCII -Value @(
    "@echo off",
    $Cmd,
    "exit /b %ERRORLEVEL%"
)

Push-Location $ScriptDir
try {
    & cmd.exe /d /c "`"$CmdFile`""
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}

Copy-Item -Force $OutFile (Join-Path $PackageDir "cloakSimV2Dynamic.mll")
Copy-Item -Force (Join-Path $RepoDir "package\README.md") (Join-Path $PackageDir "README.md")
Copy-Item -Force (Join-Path $RepoDir "package\cpf_dynamic_mesh_setup.py") (Join-Path $PackageDir "cpf_dynamic_mesh_setup.py")
Write-Host "Built $OutFile"
