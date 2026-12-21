from django.conf import settings
from django.db import migrations


def pergunta(chave, titulo, tipo="texto_curto", obrigatoria=True, **extra):
    return dict(chave=chave, titulo=titulo, tipo=tipo, obrigatoria=obrigatoria, **extra)


TEMPLATES = [
    ("Template Inscrição", "inscricao", "Modelo padrão para inscrição em eventos. Adapte as perguntas às necessidades do evento.", [
        pergunta("nome", "Nome completo"),
        pergunta("nome_social", "Nome social", obrigatoria=False),
        pergunta("email", "E-mail", validacao="email"),
        pergunta("telefone", "Telefone / WhatsApp"),
        pergunta("instituicao", "Instituição / escola"),
        pergunta("funcao", "Cargo / função", obrigatoria=False),
        pergunta("cidade", "Município"),
        pergunta("estado", "Estado (UF)"),
        pergunta("modalidade", "Modalidade de participação", "multipla_escolha", opcoes=["Presencial", "On-line"]),
        pergunta("acessibilidade", "Necessidades de acessibilidade", "paragrafo", False),
        pergunta("observacoes", "Observações adicionais", "paragrafo", False),
        pergunta("confirmacao", "Confirmo os dados informados e solicito minha inscrição no evento.", "caixas_selecao", opcoes=["Confirmo"]),
    ]),
    ("Template Submisão", "submissao", "Baseado nos modelos de trabalho acadêmico e relato de experiência. Autores, coautores e termos são preenchidos nas etapas próprias da inscrição.", [
        pergunta("titulo", "Título da proposta / prática"),
        pergunta("tipo_trabalho", "Tipo de trabalho", "multipla_escolha", opcoes=["Trabalho acadêmico", "Relato de experiência"]),
        pergunta("modalidade_apresentacao", "Apresentação do trabalho", "multipla_escolha", opcoes=["Presencial", "On-line"]),
        pergunta("eixo_proposta", "Eixo da proposta", obrigatoria=False),
        pergunta("resumo", "Resumo / justificativa dos conteúdos abordados", "paragrafo"),
        pergunta("apresentacao", "Apresentação do relato de experiência", "paragrafo", False),
        pergunta("periodo_inicio", "Início do período de realização", "data"),
        pergunta("periodo_fim", "Fim do período de realização", "data"),
        pergunta("turnos", "Turnos de desenvolvimento da atividade", "caixas_selecao", opcoes=["Manhã", "Tarde", "Noite"]),
        pergunta("duracao", "Duração (ex.: 2 dias ou 1 semestre)"),
        pergunta("carga_horaria", "Carga horária (horas)", validacao="numeros"),
        pergunta("estado", "Estado de realização", obrigatoria=False),
        pergunta("municipios", "Municípios alcançados e quantidade de participantes", "paragrafo", False),
        pergunta("caracterizacao_publico", "Caracterização do público", "paragrafo"),
        pergunta("objetivo_geral", "Objetivo geral", "paragrafo"),
        pergunta("objetivos_especificos", "Objetivos específicos", "paragrafo"),
        pergunta("desenvolvimento_metodologico", "Desenvolvimento metodológico", "paragrafo"),
        pergunta("consideracoes", "Considerações finais e aprendizagens", "paragrafo"),
        pergunta("referencias", "Referências", "paragrafo"),
        pergunta("arquivo", "Arquivo do trabalho", "arquivo", descricao="Anexe o trabalho em PDF."),
        pergunta("autorizacao_imagens", "Autorização para publicação de imagens", "multipla_escolha", False, opcoes=["Autorizo publicação com uso das imagens", "Autorizo publicação sem o uso das imagens"]),
    ]),
    ("Template Avaliação", "avaliacao", "Modelo baseado na avaliação de trabalhos existente, com notas de 1 a 5, parecer e recomendação.", [
        *[pergunta(chave, titulo, "escala_linear", minimo=1, maximo=5, rotulo_inicial="1", rotulo_final="5") for chave, titulo in [
            ("nota_relevancia", "Relevância"), ("nota_metodologia", "Metodologia"),
            ("nota_clareza", "Clareza"), ("nota_contribuicao", "Contribuição para a EJA"),
        ]],
        pergunta("parecer", "Parecer para a coordenação", "paragrafo"),
        pergunta("observacoes_autor", "Orientações para os autores", "paragrafo"),
        pergunta("recomendacao", "Recomendação", "multipla_escolha", opcoes=["Aceitar", "Aceitar com ajustes", "Não aceitar"]),
    ]),
]


def criar_templates(apps, schema_editor):
    alias = schema_editor.connection.alias
    Usuario = apps.get_model(settings.AUTH_USER_MODEL)
    Formulario = apps.get_model("formularios", "Formulario")
    Versao = apps.get_model("formularios", "VersaoFormulario")
    # Um proprietário técnico inativo permite migrar inclusive um banco vazio.
    usuario, _ = Usuario.objects.using(alias).get_or_create(
        username="__templates_formularios__",
        defaults={"is_active": False, "password": "!"},
    )
    for titulo, tipo, descricao, estrutura in TEMPLATES:
        formulario, criado = Formulario.objects.using(alias).get_or_create(
            titulo=titulo, tipo=tipo, criado_por_id=usuario.pk,
            defaults={"descricao": descricao},
        )
        if criado:
            Versao.objects.using(alias).create(
                formulario_id=formulario.pk, numero=1, publicada=True, estrutura=estrutura,
            )


class Migration(migrations.Migration):
    dependencies = [("formularios", "0002_imagemformulario")]
    # Preserva templates que podem ter sido vinculados a atividades ou respondidos.
    operations = [migrations.RunPython(criar_templates, migrations.RunPython.noop)]
