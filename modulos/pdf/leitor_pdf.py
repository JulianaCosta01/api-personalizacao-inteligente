import os
import pymupdf4llm

def converter_pdf_para_md(caminho_pdf: str) -> str:
    """
    Converte o PDF para Markdown com pymupdf4llm, grava em 'conteudo.md' na pasta do PDF
    e devolve o caminho desse arquivo.
    """
    print(f"\nLendo PDF e convertendo para Markdown com pymupdf4llm: {caminho_pdf}")
    
    # Sem imagens embutidas: o base64 só ocuparia o contexto da LLM
    md_text = pymupdf4llm.to_markdown(caminho_pdf, embed_images=False)
    
    base_dir = os.path.dirname(os.path.abspath(caminho_pdf))
    caminho_md = os.path.join(base_dir, "conteudo.md")
    
    print(f"Salvando o conteúdo completo convertido em: {caminho_md}")
    with open(caminho_md, "w", encoding="utf-8") as f:
        f.write(md_text)
        
    return caminho_md