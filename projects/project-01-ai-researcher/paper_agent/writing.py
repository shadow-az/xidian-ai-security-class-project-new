import asyncio
import argparse
from pathlib import Path

async def writing(research_field: str, instance_id: str):
    from paper_agent.abstract_composing import abstract_composing
    from paper_agent.conclusion_composing import conclusion_composing
    from paper_agent.experiments_composing import experiments_composing
    from paper_agent.introduction_composing import introduction_composing
    from paper_agent.methodology_composing_using_template import methodology_composing
    from paper_agent.related_work_composing_using_template import related_work_composing
    from paper_agent.tex_writer import compile_latex_project
    from paper_agent.writing_fix import clean_tex_files_in_folder, process_tex_file

    await methodology_composing(research_field, instance_id)
    await related_work_composing(research_field, instance_id)
    await experiments_composing(research_field, instance_id)
    await introduction_composing(research_field, instance_id)
    await conclusion_composing(research_field, instance_id)
    await abstract_composing(research_field, instance_id)

    target_folder = f"{research_field}/target_sections/{instance_id}"
    clean_tex_files_in_folder(target_folder)

    tex_file_path = f'{research_field}/target_sections/{instance_id}/related_work.tex'
    bib_file_path = f'{research_field}/target_sections/{instance_id}/iclr2025_conference.bib'
    process_tex_file(tex_file_path, bib_file_path)

    project_directory = f'{research_field}/target_sections/{instance_id}'
    main_file = "iclr2025_conference.tex"
    compile_latex_project(project_directory, main_file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--research_field", type=str, default="vq")
    parser.add_argument("--instance_id", type=str, default="rotation_vq")
    parser.add_argument("--workflow-dir", type=Path, help="从研究工作流的检索证据和方案生成论文")
    parser.add_argument("--focus", default="", help="论文希望明确的研究边界")
    parser.add_argument("--course", action="store_true", help="使用扩展的课程论文结构")
    args = parser.parse_args()
    if args.workflow_dir is None:
        asyncio.run(writing(args.research_field, args.instance_id))
    else:
        from paper_agent.workflow_paper import write_paper

        try:
            write_paper(args.workflow_dir, args.focus, course=args.course)
        except (OSError, ValueError, KeyError) as exc:
            parser.exit(1, f"论文生成失败：{exc}\n")
        print(f"01 已生成论文正文：{args.workflow_dir / 'paper.md'}")
