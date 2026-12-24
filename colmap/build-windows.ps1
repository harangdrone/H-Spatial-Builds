# Build COLMAP for Windows (x64) from source.  Usage: colmap\build-windows.ps1 <work folder> <output folder>
param([Parameter(Mandatory)][string]$Work, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = "Stop"
$Here = $PSScriptRoot
$W = (New-Item -ItemType Directory -Force $Work).FullName
$O = (New-Item -ItemType Directory -Force $Out).FullName
$V = @{}; Get-Content "$Here\versions.env" | ForEach-Object { $k, $x = $_ -split "=", 2; $V[$k] = $x }
$Triplet = "x64-windows-hs"
function Run { param([string]$Exe) & $Exe @args; if ($LASTEXITCODE -ne 0) { throw "$Exe failed ($LASTEXITCODE)" } }

# libraries
if (!(Test-Path "$W\vcpkg\vcpkg.exe")) {
  if (!(Test-Path "$W\vcpkg\.git")) {      # the folder may already hold downloads kept from an earlier run
    Run git init -q "$W\vcpkg"
    Run git -C "$W\vcpkg" remote add origin https://github.com/microsoft/vcpkg
    Run git -C "$W\vcpkg" fetch -q origin
  }
  Run git -C "$W\vcpkg" checkout -q $V.VCPKG_COMMIT
  Run "$W\vcpkg\bootstrap-vcpkg.bat" -disableMetrics
}
Run "$W\vcpkg\vcpkg.exe" install "--x-manifest-root=$Here" "--overlay-triplets=$Here\triplets" "--triplet=$Triplet" "--x-install-root=$W\installed" "--x-buildtrees-root=$W\bt"

# COLMAP
if (!(Test-Path "$W\colmap\.git")) { Run git clone -q --depth 1 --branch $V.COLMAP_TAG https://github.com/colmap/colmap "$W\colmap" }
"SiftGPU", "LSD" | ForEach-Object { if (Test-Path "$W\colmap\src\thirdparty\$_") { Remove-Item -Recurse -Force "$W\colmap\src\thirdparty\$_" } }      # not built and not passed on
Get-ChildItem "$Here\patches\*.patch" | ForEach-Object {      # apply each patch once
  & git -C "$W\colmap" apply --reverse --check --ignore-whitespace $_.FullName 2>$null
  if ($LASTEXITCODE -ne 0) { Run git -C "$W\colmap" apply --ignore-whitespace $_.FullName }
}
$Opts = Get-Content "$Here\cmake-options.txt" | Where-Object { $_ -and $_ -notmatch "CMAKE_BUILD_TYPE" }
Run cmake -S "$W\colmap" -B "$W\build" -G "Visual Studio 17 2022" -A x64 @Opts "-DCMAKE_EXE_LINKER_FLAGS=/MAP" `
  "-DCMAKE_TOOLCHAIN_FILE=$W\vcpkg\scripts\buildsystems\vcpkg.cmake" "-DVCPKG_INSTALLED_DIR=$W\installed" `
  "-DVCPKG_TARGET_TRIPLET=$Triplet" "-DVCPKG_OVERLAY_TRIPLETS=$Here\triplets"
Run cmake --build "$W\build" --config Release --target colmap_main --parallel
# the same program with the nearest-neighbour library built for AVX2 (faster matching on the CPU; needs a CPU with AVX2)
Run cmake -S "$W\colmap" -B "$W\build-avx2" -G "Visual Studio 17 2022" -A x64 @Opts "-DHS_FAISS_AVX2=ON" "-DCMAKE_EXE_LINKER_FLAGS=/MAP" `
  "-DCMAKE_TOOLCHAIN_FILE=$W\vcpkg\scripts\buildsystems\vcpkg.cmake" "-DVCPKG_INSTALLED_DIR=$W\installed" `
  "-DVCPKG_TARGET_TRIPLET=$Triplet" "-DVCPKG_OVERLAY_TRIPLETS=$Here\triplets"
Run cmake --build "$W\build-avx2" --config Release --target colmap_main --parallel
# the link map must show the AVX2 code of the library in that program, and not in the first one
$MapAvx2 = Get-ChildItem (Get-ChildItem "$W\build-avx2" -Recurse -Filter colmap.exe | Select-Object -First 1).DirectoryName -Filter *.map | Select-Object -First 1
$Map = Get-ChildItem (Get-ChildItem "$W\build" -Recurse -Filter colmap.exe | Select-Object -First 1).DirectoryName -Filter *.map | Select-Object -First 1
if (!$MapAvx2 -or !$Map) { throw "link map not found" }
foreach ($Part in "distances_avx2", "sq-avx2") {
  if (!(Select-String -Path $MapAvx2.FullName -Pattern $Part -SimpleMatch -Quiet)) { throw "the AVX2 program does not contain $Part" }
  if (Select-String -Path $Map.FullName -Pattern $Part -SimpleMatch -Quiet) { throw "the first program contains $Part" }
}

# package
$P = "$O\colmap"
if (Test-Path $P) { Remove-Item -Recurse -Force $P }
New-Item -ItemType Directory -Force "$P\bin" | Out-Null
$Exe = Get-ChildItem "$W\build" -Recurse -Filter colmap.exe | Select-Object -First 1
Copy-Item $Exe.FullName "$P\bin\"
$ExeAvx2 = Get-ChildItem "$W\build-avx2" -Recurse -Filter colmap.exe | Select-Object -First 1
Copy-Item $ExeAvx2.FullName "$P\bin\colmap-avx2.exe"
Get-ChildItem $Exe.DirectoryName -Filter *.dll | Copy-Item -Destination "$P\bin\"
# Microsoft Visual C++ runtime files that the program needs (redistributable with Visual Studio)
$VS = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -property installationPath
$Redist = Get-ChildItem "$VS\VC\Redist\MSVC" -Directory | Where-Object { Test-Path "$($_.FullName)\x64\Microsoft.VC143.CRT" } | Sort-Object Name | Select-Object -Last 1
Get-ChildItem "$($Redist.FullName)\x64\Microsoft.VC143.CRT\*.dll" | Where-Object { $_.Name -match '^(msvcp140|vcruntime140)' } | Copy-Item -Destination "$P\bin\"
Copy-Item "$($Redist.FullName)\x64\Microsoft.VC143.OpenMP\vcomp140.dll" "$P\bin\"
Run python "$Here\..\tools\collect_licenses.py" $P --installed "$W\installed\$Triplet" --colmap "$W\colmap" --deps "$W\build\_deps" --downloads "$W\vcpkg\downloads" --also "bin/colmap-avx2.exe: same source, libraries and options, plus -DHS_FAISS_AVX2=ON" --command "colmap\build-windows.ps1 <work folder> <output folder> (GitHub Actions, windows-2022, Visual Studio 2022)"
"The msvcp140*.dll, vcruntime140*.dll and vcomp140.dll files in bin are the Microsoft Visual C++ runtime ($($Redist.Name)), copied from the redistributable folder of Visual Studio and distributed under the Microsoft Visual Studio license terms for distributable code. These files are Microsoft software and are not covered by the open source licenses of this package. You may use and pass them on only unmodified and together with this program. You may not reverse engineer, decompile or disassemble them, except where the law allows it, or remove Microsoft's notices. By using or passing on these files you agree to these terms." | Out-File -Encoding utf8 "$P\licenses\microsoft-visual-cpp-runtime.txt"
& "$W\vcpkg\vcpkg.exe" list "--x-install-root=$W\installed" | Out-File -Encoding utf8 "$P\licenses\_library-versions.txt"
$OldPath = $env:PATH; $env:PATH = "$env:SystemRoot\System32"     # the program must start with nothing but Windows on PATH
Run "$P\bin\colmap.exe" help | Select-Object -First 1
Run "$P\bin\colmap-avx2.exe" help | Select-Object -First 1
$env:PATH = $OldPath

# source of everything that went into the program
& "$W\vcpkg\vcpkg.exe" list "--x-install-root=$W\installed" | Out-File -Encoding utf8 "$W\installed-list.txt"
if (Test-Path "$W\build\_deps-src") { Remove-Item -Recurse -Force "$W\build\_deps-src" }
New-Item -ItemType Directory -Force "$W\build\_deps-src" | Out-Null
Get-ChildItem "$W\build\_deps" -Directory -Filter *-src | ForEach-Object { Copy-Item -Recurse $_.FullName "$W\build\_deps-src\" }
Run python "$Here\..\tools\collect_sources.py" "$O\hs-colmap-x86_64-pc-windows-msvc-source.tar" --vcpkg "$W\vcpkg" --installed-list "$W\installed-list.txt" --versioned "$W\bt\versioning_\versions" `
  --tree "colmap=$W\colmap" --tree "colmap-fetched=$W\build\_deps-src" --note "$Here\SOURCE-NOTE.txt"
