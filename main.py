import os
import sys

# No macOS a libpango do Homebrew, exigida pelo WeasyPrint, entra no caminho e o processo reinicia
if sys.platform == 'darwin' and "/opt/homebrew/lib" not in os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", ""):
    os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = "/opt/homebrew/lib:" + os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
    os.execv(sys.executable, ['python'] + sys.argv)

from modulos.aluno.questionario import aplicar_questionario, mapear_dimensoes, exibir_resultado
from modulos.pdf.leitor_pdf import converter_pdf_para_md
from modulos.llm.rewrite import adaptar_material
from modulos.llm.image_generator import processar_imagens
from modulos.pdf.gerador_pdf import gerar_pdf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CAMINHO_PDF = os.path.join(BASE_DIR, "disciplina.pdf")

if __name__ == "__main__":

    print("\n" + "="*60)
    print("   SISTEMA DE PERSONALIZAÇÃO DE MATERIAIS DIDÁTICOS")
    print("="*60)

    if not os.path.exists(CAMINHO_PDF):
        print("\nO ARQUIVO 'disciplina.pdf' NÃO FOI ENCONTRADO NA PASTA! Por favor, adicione o arquivo base.")
        raise SystemExit(0)
    
    print(f"\nPDF base detectado: {os.path.basename(CAMINHO_PDF)}")

    # Perfil de Felder-Silverman pelo questionário reduzido
    respostas = aplicar_questionario()
    dimensoes = mapear_dimensoes(respostas)
    exibir_resultado(dimensoes)

    caminho_md = converter_pdf_para_md(CAMINHO_PDF)

   

    # O PDF inteiro é tratado como um único assunto, sem escolha de capítulo
    print("\nCarregando todo o conteúdo da disciplina (arquivo único)...")
    assunto_escolhido = "Conteúdo Integral da Disciplina"
    
    with open(caminho_md, "r", encoding="utf-8") as arquivo:
        texto_assunto = arquivo.read()

    # Cópia com outro nome, mantida por compatibilidade com o resto do protótipo
    caminho_assunto_md = os.path.join(BASE_DIR, "assunto_selecionado.md")
    with open(caminho_assunto_md, "w", encoding="utf-8") as f_md:
        f_md.write(texto_assunto)
    print(f"\nConteúdo integral carregado e salvo em: {caminho_assunto_md}")

    print("\nAdaptando o material ao seu perfil de aprendizagem...")
    material_adaptado = adaptar_material(
        dimensoes=dimensoes,
        assunto=assunto_escolhido,
        texto=texto_assunto,
    )

    # As sugestões de imagem viram blocos de texto; nenhuma imagem é gerada
    material_adaptado = processar_imagens(material_adaptado)

    # LaTeX que o modelo deixar escapar vira texto Unicode
    from limpar_latex import processar_markdown
    print("\nExecutando limpeza de segurança (LaTeX -> Unicode)...")
    material_adaptado = processar_markdown(material_adaptado)

    caminho_pdf = gerar_pdf(
        material_adaptado=material_adaptado,
        assunto=assunto_escolhido,
        dimensoes=dimensoes,
    )

    print("\n" + "="*60)
    print("   MATERIAL PERSONALIZADO GERADO COM SUCESSO!")
    print("="*60)
    print(f"\n  Arquivo salvo em: {caminho_pdf}\n")
    print("="*60)
