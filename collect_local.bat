@echo off
chcp 65001 >nul
rem ============================================
rem 本地采集工具 - 三种模式菜单
rem ============================================

set PROJECT_DIR=D:\Projects\reviewStock\review_a
cd /d "%PROJECT_DIR%"

echo.
echo ============================================
echo  本地采集工具 v2.0
echo  目录: %PROJECT_DIR%
echo ============================================
echo.
echo 模式说明:
echo   1) full        - 全量采集（所有数据集）
echo   2) incremental - 增量补全（仅采集缺失数据集）
echo   3) single      - 单数据集（指定单个数据集）
echo.
echo 数据集列表:
echo   limit_up, limit_down, prev_limit_up, strong_stocks,
echo   lhb, industry_sectors, concept_sectors, snapshots
echo.

if not exist .env (
    echo [警告] 未找到 .env 文件
    echo 请先复制 .env.example 为 .env 并填入 Supabase 配置
    echo.
    pause
    exit /b 1
)

echo 请选择模式:
echo.
set /p MODE=输入模式编号 [1=full, 2=incremental, 3=single，默认1]: 
if "%MODE%"=="" set MODE=1

if "%MODE%"=="1" (
    echo.
    echo [模式1] 全量采集
    set /p START=起始日期 (YYYY-MM-DD，默认今天):
    set /p END=结束日期 (YYYY-MM-DD，默认今天):
    if "%START%"=="" set START=%date:~0,4%-%date:~5,2%-%date:~8,2%
    if "%END%"=="" set END=%date:~0,4%-%date:~5,2%-%date:~8,2%
    echo 执行: python collect_local.py full --start-date %START% --end-date %END%
    python collect_local.py full --start-date "%START%" --end-date "%END%"
)
else if "%MODE%"=="2" (
    echo.
    echo [模式2] 增量补全（仅采集缺失数据集）
    set /p START=起始日期 (YYYY-MM-DD):
    set /p END=结束日期 (YYYY-MM-DD):
    if not "%START%"=="" if not "%END%"=="" (
        echo 执行: python collect_local.py incremental --start-date %START% --end-date %END%
        python collect_local.py incremental --start-date "%START%" --end-date "%END%"
    ) else (
        echo 日期不能为空
    )
)
else if "%MODE%"=="3" (
    echo.
    echo [模式3] 单数据集采集
    echo 可选数据集: limit_up, limit_down, prev_limit_up, strong_stocks, lhb, industry_sectors, concept_sectors, snapshots
    set /p DATASET=数据集名称:
    set /p DATE=采集日期 (YYYY-MM-DD，默认今天):
    if "%DATE%"=="" set DATE=%date:~0,4%-%date:~5,2%-%date:~8,2%
    if not "%DATASET%"=="" if not "%DATE%"=="" (
        echo 执行: python collect_local.py single --date %DATE% --only %DATASET%
        python collect_local.py single --date "%DATE%" --only "%DATASET%"
    ) else (
        echo 数据集或日期不能为空
    )
)
else (
    echo 无效选项
)

echo.
echo ============================================
echo 完成
echo ============================================
pause