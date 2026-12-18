@echo off
chcp 65001 >nul
rem ============================================
rem 本地补全采集批处理脚本
rem 用法：双击运行，或命令行传参
rem ============================================

set PROJECT_DIR=D:\Projects\reviewStock\review_a
cd /d "%PROJECT_DIR%"

echo.
echo ============================================
echo  本地补全采集工具
echo  目录: %PROJECT_DIR%
echo ============================================
echo.

rem 检查 .env 是否存在
if not exist .env (
    echo [警告] 未找到 .env 文件
    echo 请先复制 .env.example 为 .env 并填入 Supabase 配置
    echo.
    pause
    exit /b 1
)

echo 请选择操作模式:
echo.
echo   1) 单日采集 (默认今天)
echo   2) 区间补全 (指定起止日期)
echo   3) 仅采集龙虎榜 (单日)
echo   4) 区间补全仅龙虎榜
echo   5) 自定义参数
echo.
set /p CHOICE=请输入选项 [1-5，默认1]: 

if "%CHOICE%"=="" set CHOICE=1

if "%CHOICE%"=="1" (
    echo.
    echo [模式1] 单日采集 (今天)
    python collect_local.py --date "%date:~0,4%-%date:~5,2%-%date:~8,2%"
)
else if "%CHOICE%"=="2" (
    echo.
    set /p START=起始日期 (YYYY-MM-DD):
    set /p END=结束日期 (YYYY-MM-DD):
    if not "%START%"=="" if not "%END%"=="" (
        echo [模式2] 区间补全: %START% ~ %END%
        python collect_local.py --start-date "%START%" --end-date "%END%"
    ) else (
        echo 日期不能为空
    )
)
else if "%CHOICE%"=="3" (
    echo.
    echo [模式3] 仅采集龙虎榜 (今天)
    python collect_local.py --date "%date:~0,4%-%date:~5,2%-%date:~8,2%" --only lhb
)
else if "%CHOICE%"=="4" (
    echo.
    set /p START=起始日期 (YYYY-MM-DD):
    set /p END=结束日期 (YYYY-MM-DD):
    if not "%START%"=="" if not "%END%"=="" (
        echo [模式4] 区间补全仅龙虎榜: %START% ~ %END%
        python collect_local.py --start-date "%START%" --end-date "%END%" --only lhb
    ) else (
        echo 日期不能为空
    )
)
else if "%CHOICE%"=="5" (
    echo.
    echo 直接传递参数给 python collect_local.py
    set /p ARGS=参数 (例如: --start-date 2026-12-01 --end-date 2026-12-18 --only lhb):
    if not "%ARGS%"=="" (
        python collect_local.py %ARGS%
    ) else (
        echo 参数不能为空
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