name: Build PS4 RDR2 Theme PKG

on:
  workflow_dispatch:

permissions:
  contents: read

env:
  CONTENT_ID: UP9000-CUSA00000_00-RDR2CAMPFIRE0002
  TITLE_ID: CUSA00000
  TITLE: RDR2 Campfire Theme
  LIBORBIS_COMMIT: 643477263b2644e0803e0f58b8726ea4e3f3b7d4
  THEME_LIB_COMMIT: aa595aa6cda8e906c7f21086b829a6b23223784e
  ANIM_FRAMES: "47"
  DOTNET_CLI_TELEMETRY_OPTOUT: "1"
  DOTNET_NOLOGO: "1"

jobs:
  encode-audio:
    name: Encode fireplace loop to ATRAC9
    runs-on: windows-latest
    timeout-minutes: 10
    defaults:
      run:
        shell: pwsh
    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Download and locate Sony ATRAC9 command-line encoder
        run: |
          $ErrorActionPreference = "Stop"
          $vendorDir = Join-Path $env:RUNNER_TEMP "ps4-at9tool"
          $archive = Join-Path $env:RUNNER_TEMP "PS4_at9tool.zip"
          New-Item -ItemType Directory -Force -Path $vendorDir | Out-Null

          $url = "https://rarewares.org/rrw/files/others/PS4_at9tool.zip"
          Invoke-WebRequest -Uri $url -OutFile $archive -MaximumRedirection 10

          if (-not (Test-Path $archive) -or (Get-Item $archive).Length -lt 4096) {
            throw "ATRAC9 encoder archive is missing or unexpectedly small."
          }

          Expand-Archive -LiteralPath $archive -DestinationPath $vendorDir -Force

          $matches = @(Get-ChildItem -LiteralPath $vendorDir -File -Recurse |
            Where-Object { $_.Name -match '^(?i:PS4_)?at9tool\.exe$' })

          if ($matches.Count -ne 1) {
            throw "Expected one PS4_at9tool.exe or at9tool.exe; found $($matches.Count)."
          }

          $tool = $matches[0].FullName
          if ((Get-Item -LiteralPath $tool).Length -lt 4096) {
            throw "ATRAC9 encoder executable is unexpectedly small."
          }

          $signature = [System.IO.File]::ReadAllBytes($tool)[0..1]
          if ($signature[0] -ne 0x4D -or $signature[1] -ne 0x5A) {
            throw "ATRAC9 encoder is not a valid Windows executable."
          }

          "AT9TOOL=$tool" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append
          "AT9TOOL_DIR=$([System.IO.Path]::GetDirectoryName($tool))" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append

      - name: Prepare and encode fireplace audio
        run: |
          $ErrorActionPreference = "Stop"

          $source = Join-Path $env:GITHUB_WORKSPACE "sound/fireplace_soft_loop.wav"
          $outputAt9 = Join-Path $env:GITHUB_WORKSPACE "sound/bgm_home.at9"
          $prepared = Join-Path $env:RUNNER_TEMP "fireplace_soft_loop_48k.wav"

          if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
            throw "Required source audio is missing: sound/fireplace_soft_loop.wav"
          }

          New-Item -ItemType Directory -Force -Path (Split-Path $outputAt9) | Out-Null

          @'
          import sys
          import wave
          import numpy as np

          source, destination = sys.argv[1:3]

          with wave.open(source, "rb") as wav:
              channels = wav.getnchannels()
              width = wav.getsampwidth()
              rate = wav.getframerate()
              frames = wav.readframes(wav.getnframes())

          if channels not in (1, 2):
              raise SystemExit(f"Unsupported WAV channel count: {channels}")
          if width not in (1, 2, 3, 4):
              raise SystemExit(f"Unsupported WAV sample width: {width}")

          if width == 1:
              samples = (np.frombuffer(frames, dtype=np.uint8).astype(np.int32) - 128) << 8
          elif width == 2:
              samples = np.frombuffer(frames, dtype="<i2").astype(np.int32)
          elif width == 3:
              raw = np.frombuffer(frames, dtype=np.uint8).reshape(-1, 3)
              samples = (raw[:, 0].astype(np.int32) |
                         (raw[:, 1].astype(np.int32) << 8) |
                         (raw[:, 2].astype(np.int32) << 16))
              samples = (samples ^ 0x800000) - 0x800000
              samples >>= 8
          else:
              samples = (np.frombuffer(frames, dtype="<i4") >> 16).astype(np.int32)

          samples = samples.reshape(-1, channels)

          if channels == 1:
              samples = np.repeat(samples, 2, axis=1)

          if rate != 48000:
              from math import gcd
              from scipy.signal import resample_poly
              divisor = gcd(rate, 48000)
              samples = resample_poly(samples, 48000 // divisor, rate // divisor, axis=0)

          samples = np.clip(samples, -32768, 32767).astype("<i2")

          with wave.open(destination, "wb") as wav:
              wav.setnchannels(2)
              wav.setsampwidth(2)
              wav.setframerate(48000)
              wav.writeframes(samples.tobytes())

          print(f"Prepared WAV: {len(samples) / 48000:.2f}s, 48 kHz, stereo, 16-bit PCM")
          '@ | Set-Content -LiteralPath (Join-Path $env:RUNNER_TEMP "prepare_audio.py") -Encoding utf8

          python -m pip install --disable-pip-version-check numpy scipy
          if ($LASTEXITCODE -ne 0) {
            throw "Failed to install audio preparation dependencies."
          }

          python (Join-Path $env:RUNNER_TEMP "prepare_audio.py") $source $prepared
          if ($LASTEXITCODE -ne 0) {
            throw "WAV preparation failed."
          }

          if (-not (Test-Path -LiteralPath $prepared -PathType Leaf) -or (Get-Item $prepared).Length -lt 44) {
            throw "Prepared WAV was not created correctly."
          }

          Push-Location $env:AT9TOOL_DIR
          try {
            & $env:AT9TOOL -e -br 144 -wholeloop $prepared $outputAt9
            if ($LASTEXITCODE -ne 0) {
              throw "ATRAC9 encoding failed with exit code $LASTEXITCODE."
            }
          }
          finally {
            Pop-Location
          }

          if (-not (Test-Path -LiteralPath $outputAt9 -PathType Leaf) -or (Get-Item $outputAt9).Length -eq 0) {
            throw "ATRAC9 encoder did not create sound/bgm_home.at9."
          }

          Write-Host "ATRAC9 output successfully created:"
          Get-Item $outputAt9 | Format-List FullName, Length

      - name: Upload ATRAC9 music
        uses: actions/upload-artifact@v4
        with:
          name: rdr2-campfire-bgm
          path: sound/bgm_home.at9
          if-no-files-found: error
          retention-days: 1

  build:
    name: Build and validate PS4 theme package
    needs: encode-audio
    runs-on: ubuntu-latest
    timeout-minutes: 25
    defaults:
      run:
        shell: bash
    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Download ATRAC9 music
        uses: actions/download-artifact@v4
        with:
          name: rdr2-campfire-bgm
          path: sound

      - name: Verify and locate downloaded ATRAC9 music
        run: |
          set -euo pipefail

          mkdir -p sound

          echo "Downloaded artifact contents:"
          find . -type f -name "bgm_home.at9" -print

          if [[ -s "sound/bgm_home.at9" ]]; then
            echo "ATRAC9 music is already in the correct location."
          else
            candidate="$(find . -type f -name "bgm_home.at9" \
              ! -path "./.git/*" -print -quit)"

            if [[ -z "$candidate" ]]; then
              echo "::error::Downloaded artifact does not contain bgm_home.at9"
              echo "Sound directory:"
              find sound -maxdepth 4 -type f -print || true
              exit 1
            fi

            echo "Found ATRAC9 music at: $candidate"
            cp "$candidate" sound/bgm_home.at9
          fi

          test -s sound/bgm_home.at9
          echo "ATRAC9 music ready:"
          ls -lh sound/bgm_home.at9

      - name: Setup .NET 8
        uses: actions/setup-dotnet@v4
        with:
          dotnet-version: "8.0.x"

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install Python dependencies
        run: python3 -m pip install --disable-pip-version-check pillow numpy imageio-ffmpeg

      - name: Validate source assets and ATRAC9
        run: |
          set -euo pipefail
          test -s sound/fireplace_soft_loop.wav
          test -s sound/bgm_home.at9
          python3 tools/validate_at9.py sound/bgm_home.at9

      - name: Fetch theme encoders
        run: |
          set -euo pipefail
          rm -rf /tmp/themelib
          git clone https://github.com/czarsazevedo-gif/czar-ps4-theme-studio.git /tmp/themelib
          git -C /tmp/themelib checkout --quiet "$THEME_LIB_COMMIT"
          test -f /tmp/themelib/app/raf.py
          test -f /tmp/themelib/app/dxt1.py
          test -f /tmp/themelib/app/mdx.py
          test -f /tmp/themelib/app/vag.py
          echo "THEME_LIB=/tmp/themelib" >> "$GITHUB_ENV"

      - name: Clone, patch and build PkgTool
        run: |
          set -euo pipefail
          rm -rf /tmp/LibOrbisPkg /tmp/pkgtool
          git clone https://github.com/maxton/LibOrbisPkg.git /tmp/LibOrbisPkg
          git -C /tmp/LibOrbisPkg checkout --quiet "$LIBORBIS_COMMIT"

          cd /tmp/LibOrbisPkg/LibOrbisPkg
          sed -i '/checkPkgVolumeType(Gp4Project/,/Unsupported PKG volume type/ s/case VolumeType\.pkg_ps4_app:/case VolumeType.pkg_ps4_theme:\n        case VolumeType.pkg_ps4_app:/' GP4/Gp4Validator.cs
          sed -i 's/iro_tag = IROTag\.None,/iro_tag = volType == GP4.VolumeType.pkg_ps4_theme ? IROTag.SS_THEME : IROTag.None,/' PKG/PkgBuilder.cs
          test "$(git diff --numstat | wc -l)" -eq 2

          sed -i "s|<TargetFramework>netcoreapp3.0</TargetFramework>|<TargetFramework>net8.0</TargetFramework>|" \
            ../LibOrbisPkg.Core/LibOrbisPkg.Core.csproj ../PkgTool.Core/PkgTool.Core.csproj

          dotnet build /tmp/LibOrbisPkg/PkgTool.Core/PkgTool.Core.csproj -c Release -o /tmp/pkgtool
          PKGTOOL=$(find /tmp/pkgtool -maxdepth 1 -name "PkgTool*.dll" | head -n 1)
          test -n "$PKGTOOL"
          echo "PKGTOOL=$PKGTOOL" >> "$GITHUB_ENV"

      - name: Generate images, RAF scene, sounds and GP4
        run: |
          set -euo pipefail

          # Confirm the required music is present before asset generation.
          test -s sound/bgm_home.at9

          # build_assets.py reads the music from theme/sound/, so stage it
          # after the clean and before the builder runs.
          rm -rf theme out
          mkdir -p theme/sound
          cp sound/bgm_home.at9 theme/sound/bgm_home.at9
          python3 tools/build_assets.py
          python3 tools/theme_extras.py

          test -s theme/theme.gp4
          test -s theme/scene/background.raf/index.xml
          cmp sound/bgm_home.at9 theme/sound/bgm_home.at9
          grep -qF 'targ_path="sound/bgm_home.at9"' theme/theme.gp4

      - name: Create param.sfo
        run: |
          set -euo pipefail
          SFO=theme/sce_sys/param.sfo
          dotnet "$PKGTOOL" sfo_new "$SFO"
          text() { dotnet "$PKGTOOL" sfo_setentry "$SFO" "$1" --type utf8 --maxsize "$2" --value "$3"; }
          int()  { dotnet "$PKGTOOL" sfo_setentry "$SFO" "$1" --type integer --value "$2"; }
          int ATTRIBUTE 0
          text CATEGORY 4 ac
          text CONTENT_ID 48 "$CONTENT_ID"
          text CONTENT_VER 8 01.00
          text FORMAT 4 obs
          int IRO_TAG 2
          text TITLE 128 "$TITLE"
          text TITLE_ID 12 "$TITLE_ID"
          text VERSION 8 01.00
          dotnet "$PKGTOOL" sfo_listentries "$SFO"

      - name: Verify theme files and console limits
        run: |
          set -euo pipefail
          for f in sce_sys/param.sfo sce_sys/icon0.png theme.xml texture/preview.png \
                   scene/background.raf/index.xml scene/background.raf/plane.mdx \
                   scene/background.raf/00.dds scene/background.raf/bg.dds \
                   scene/background.raf/fire.mdx sound/se_cursor.vag \
                   sound/se_decide.vag sound/se_cancel.vag sound/bgm_home.at9; do
            test -s "theme/$f" || { echo "::error::Missing or empty: theme/$f"; exit 1; }
          done

          python3 - <<'PY'
          import xml.etree.ElementTree as ET
          from pathlib import Path

          raf = Path("theme/scene/background.raf")
          scene = ET.parse(raf / "index.xml").getroot()
          actors = len(scene.findall("./actor"))
          dds = list(raf.glob("*.dds"))
          dds_bytes = sum(p.stat().st_size for p in dds)

          assert actors <= 48, f"RAF has {actors} actors (maximum 48)"
          assert len(dds) <= 48, f"RAF has {len(dds)} DDS textures (maximum 48)"
          assert dds_bytes <= 6 * 1024 * 1024, f"RAF DDS payload is {dds_bytes} bytes"
          assert Path("theme/sound/bgm_home.at9").stat().st_size <= 2 * 1024 * 1024

          xml = ET.parse("theme/theme.xml").getroot()
          assert xml.findtext("homebgm-enable") == "True"
          print(f"RAF validation: {actors} actors, {len(dds)} DDS, {dds_bytes} bytes")
          PY

          ls -lhR theme/

      - name: Build and validate PKG
        run: |
          set -euo pipefail
          mkdir -p out
          dotnet "$PKGTOOL" pkg_build "$PWD/theme/theme.gp4" "$PWD/out" | tee build.log
          if grep -qE "FATAL ERROR|WARNING|Command line error" build.log; then
            echo "::error::PkgTool reported a problem"; exit 1
          fi

          PKG="out/$CONTENT_ID.pkg"
          test -s "$PKG"
          dotnet "$PKGTOOL" pkg_validate "$PKG" | tee validate.log
          grep -q "^\[OK\]" validate.log
          if grep -q "^\[ERROR\]" validate.log; then
            echo "::error::PKG validation failed"; exit 1
          fi

          test "$(od -An -tx1 -j 152 -N 4 "$PKG" | tr -d ' \n')" = "00000002"
          ls -lh out/

      - name: Upload PKG and build reports
        uses: actions/upload-artifact@v4
        with:
          name: RDR2-Campfire-Theme-PKG
          path: |
            out/*.pkg
            build.log
            validate.log
          if-no-files-found: error
          retention-days: 30
