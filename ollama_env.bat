@echo off
REM =============================================================================
REM Ambiente Ollama + AMD ROCm (Windows) — RX 9000 / 7000 e similares.
REM Este ficheiro e chamado com:  CALL "%~dp0ollama_env.bat"
REM Nao use SETLOCAL aqui: as variaveis devem ficar visiveis para quem chamou.
REM =============================================================================

REM Workaround antigo que forcava CPU ao desligar HIP
if "%HIP_VISIBLE_DEVICES%"=="-1" set HIP_VISIBLE_DEVICES=

REM Nao forcar Vulkan; queremos ROCm para o LLM.
set OLLAMA_VULKAN=

set OLLAMA_LLM_LIBRARY=rocm
set OLLAMA_FLASH_ATTENTION=1
set OLLAMA_KEEP_ALIVE=30m

REM Kernels rocBLAS gfx12xx costumam vir do HIP SDK, nao do instalador do Ollama.
if not defined ROCBLAS_TENSILE_LIBPATH (
  if exist "C:\Program Files\AMD\ROCm\7.1\bin\rocblas\library" (
    set "ROCBLAS_TENSILE_LIBPATH=C:\Program Files\AMD\ROCm\7.1\bin\rocblas\library"
  )
)
if not defined ROCBLAS_TENSILE_LIBPATH (
  if exist "C:\Program Files\AMD\ROCm\7.0\bin\rocblas\library" (
    set "ROCBLAS_TENSILE_LIBPATH=C:\Program Files\AMD\ROCm\7.0\bin\rocblas\library"
  )
)
if not defined ROCBLAS_TENSILE_LIBPATH (
  if exist "C:\Program Files\AMD\ROCm\6.3\bin\rocblas\library" (
    set "ROCBLAS_TENSILE_LIBPATH=C:\Program Files\AMD\ROCm\6.3\bin\rocblas\library"
  )
)

REM RX 9070 XT (gfx1201): se o ROCm nao inicializar, tente este override.
REM Para desativar: set AMD_SKIP_GFX_OVERRIDE=1 antes de run.bat
if not defined AMD_SKIP_GFX_OVERRIDE (
  if not defined HSA_OVERRIDE_GFX_VERSION (
    set "HSA_OVERRIDE_GFX_VERSION=12.0.1"
  )
)

REM Com iGPU + dedicada, o ROCm as vezes escolhe o chip errado.
REM Antes de run.bat:  set AMD_GPU_INDEX=1   (ou 0 — experimente)
if defined AMD_GPU_INDEX (
  set "HIP_VISIBLE_DEVICES=%AMD_GPU_INDEX%"
  set "ROCR_VISIBLE_DEVICES=%AMD_GPU_INDEX%"
)
