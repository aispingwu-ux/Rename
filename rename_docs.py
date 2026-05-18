"""
PDF 智能重命名脚本
- 扫描指定文件夹中所有 DOC 开头的 PDF
- 用 Claude API 视觉识别内容
- 建议新文件名格式：组织名-内容简介-金额-时间
- 交互确认后执行重命名

依赖安装：
    pip install anthropic pdf2image pillow
    Windows 还需安装 poppler：https://github.com/oschwartz10612/poppler-windows/releases
    解压后把 bin 目录路径填入下方 POPPLER_PATH
"""

import os
import sys
import base64
import json
import re
from pathlib import Path

# ── 配置区 ────────────────────────────────────────────────
FOLDER = r"D:\GESAC DE Dropbox\Clark Wu\GEGM\00.扫描件存档"
API_KEY = ""   # 填入你的 Anthropic API Key，或设置环境变量 ANTHROPIC_API_KEY
POPPLER_PATH = r"D:\GESAC DE Dropbox\Clark Wu\Personal Data\Github\Poppler\poppler-26.02.0\Library\bin" # Windows 用户填写 poppler bin 目录，Mac/Linux 留空
# ─────────────────────────────────────────────────────────

import anthropic
from pdf2image import convert_from_path


def pdf_to_base64_images(pdf_path: Path, max_pages: int = 2) -> list[str]:
    """将 PDF 前几页转为 base64 图片"""
    kwargs = {"first_page": 1, "last_page": max_pages, "dpi": 150}
    if POPPLER_PATH and os.path.isdir(POPPLER_PATH):
        kwargs["poppler_path"] = POPPLER_PATH

    images = convert_from_path(str(pdf_path), **kwargs)
    result = []
    for img in images:
        from io import BytesIO
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=85)
        result.append(base64.standard_b64encode(buf.getvalue()).decode())
    return result


def analyze_pdf(client: anthropic.Anthropic, pdf_path: Path) -> dict:
    """调用 Claude 分析 PDF 内容，返回重命名信息"""
    print(f"  📖 正在识别：{pdf_path.name} ...", end="", flush=True)

    try:
        images_b64 = pdf_to_base64_images(pdf_path)
    except Exception as e:
        print(f" ❌ 图片转换失败: {e}")
        return None

    # 构建消息内容
    content = []
    for b64 in images_b64:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}
        })
    content.append({
        "type": "text",
        "text": (
            "请仔细阅读这份扫描文件，然后只输出一个 JSON 对象（不加任何多余文字）：\n"
            "{\n"
            '  "organization": "对方组织/公司名称（简短英文或中文，如VW大众、SEGRO、Telekom）",\n'
            '  "content": "内容简介（2-5个字，如租金账单、电费账单、服务合同、保险通知、工资单）",\n'
            '  "amount": "金额含货币单位（如1234EUR、500USD，若无金额则填无金额）",\n'
            '  "date": "文件日期YYYYMM格式（如202605，若不确定则用扫描日期）",\n'
            '  "suggested_name": "建议文件名不含后缀（格式：组织名-内容简介-金额-时间）",\n'
            '  "summary": "一句话说明文件内容（中文20字内）"\n'
            "}"
        )
    })

    try:
        resp = client.messages.create(
            model="claude-opus-4-5",
            max_tokens=500,
            messages=[{"role": "user", "content": content}]
        )
        raw = resp.content[0].text.strip()
        # 清理可能的 markdown 代码块
        raw = re.sub(r"```(?:json)?|```", "", raw).strip()
        data = json.loads(raw)
        print(f" ✅ {data.get('suggested_name', '?')}")
        return data
    except json.JSONDecodeError as e:
        print(f" ⚠️  JSON解析失败，原始回复：{raw[:100]}")
        return None
    except Exception as e:
        print(f" ❌ API错误: {e}")
        return None


def sanitize_filename(name: str) -> str:
    """移除文件名中的非法字符"""
    return re.sub(r'[\\/:*?"<>|]', "-", name)


def main():
    # 获取 API Key
    api_key = API_KEY or os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        print("❌ 请在脚本顶部填入 API_KEY，或设置环境变量 ANTHROPIC_API_KEY")
        sys.exit(1)

    folder = Path(FOLDER)
    if not folder.exists():
        print(f"❌ 文件夹不存在：{folder}")
        sys.exit(1)

    # 找出所有 DOC 开头的 PDF
    pdfs = sorted([f for f in folder.iterdir()
                   if f.is_file() and f.name.upper().startswith("DOC") and f.suffix.lower() == ".pdf"])

    if not pdfs:
        print("⚠️  未找到 DOC 开头的 PDF 文件")
        sys.exit(0)

    print(f"\n📁 文件夹：{folder}")
    print(f"📄 找到 {len(pdfs)} 个文件待处理\n")

    client = anthropic.Anthropic(api_key=api_key)

    # 分析每个文件
    rename_plan = []  # [(old_path, new_path, info)]
    for pdf in pdfs:
        info = analyze_pdf(client, pdf)
        if info and info.get("suggested_name"):
            new_name = sanitize_filename(info["suggested_name"]) + ".pdf"
            new_path = pdf.parent / new_name
            rename_plan.append((pdf, new_path, info))
        else:
            rename_plan.append((pdf, None, info))

    # 显示重命名计划
    print("\n" + "="*60)
    print("📋 重命名计划（请确认）：")
    print("="*60)
    for i, (old, new, info) in enumerate(rename_plan, 1):
        print(f"\n[{i}] {old.name}")
        if new:
            print(f"  → {new.name}")
            if info:
                print(f"  📝 {info.get('summary', '')}")
        else:
            print(f"  → ⚠️  跳过（识别失败）")

    print("\n" + "="*60)

    # 逐个确认
    print("\n请选择操作：")
    print("  [A] 全部确认执行")
    print("  [S] 逐个确认")
    print("  [Q] 退出不做任何修改")
    choice = input("\n请输入 A/S/Q：").strip().upper()

    if choice == "Q":
        print("已取消，未做任何修改。")
        return

    for i, (old, new, info) in enumerate(rename_plan, 1):
        if new is None:
            continue

        if choice == "S":
            print(f"\n[{i}/{len(rename_plan)}] {old.name}")
            print(f"  → {new.name}")
            confirm = input("  执行？(Y/n/e编辑)：").strip().lower()
            if confirm == "n":
                print("  跳过")
                continue
            elif confirm == "e":
                custom = input("  输入新文件名（不含.pdf）：").strip()
                if custom:
                    new = old.parent / (sanitize_filename(custom) + ".pdf")

        # 执行重命名
        try:
            if new.exists():
                print(f"  ⚠️  目标文件已存在，跳过：{new.name}")
                continue
            old.rename(new)
            print(f"  ✅ 已重命名：{old.name} → {new.name}")
        except Exception as e:
            print(f"  ❌ 重命名失败：{e}")

    print("\n✅ 全部完成！")


if __name__ == "__main__":
    main()
