from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from ..forms import CoautorFormSet, TrabalhoForm
from ..models import (
    Atividade,
    Cidade,
    Coautor,
    CorRaca,
    EducadorEstadoCivil,
    EducadorGenero,
    EixoProposta,
    Endereco,
    Estado,
    Formacao,
    Inscricao,
    Modalidade,
    Nivel,
    ProgramacaoSala,
    RascunhoInscricao,
    Refeicao,
    Sala,
    Situacao,
    TematicaSala,
    Trabalho,
    TrabalhoMunicipio,
)


class AtividadeFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="participante@example.com",
            email="participante@example.com",
            first_name="Participante",
            password="SenhaForte2026!",
        )
        self.coauthor_user = get_user_model().objects.create_user(
            username="coautora@example.com",
            email="coautora@example.com",
            first_name="Pessoa",
            last_name="Coautora",
            password="SenhaForte2026!",
        )
        agora = timezone.now()
        self.atividade = Atividade.objects.create(
            tipo_id=Atividade.Tipo.EVENTO,
            vagas=100,
            vagas_online=100,
            titulo="Seminário de Educação de Jovens e Adultos",
            descricao="Encontro para troca de experiências.",
            local="Auditório central",
            link="https://example.com/encontro-online",
            data_inicio=agora + timedelta(days=20),
            data_fim=agora + timedelta(days=21),
            inscricoes_inicio=agora - timedelta(days=1),
            inscricoes_fim=agora + timedelta(days=10),
            permite_submissao=True,
            submissoes_fim=agora + timedelta(days=12),
        )
        self.client.force_login(self.user)

    def personal_data(self):
        estado = Estado.objects.get(sigla="AL")
        cidade = Cidade.objects.filter(estado=estado).first()
        nivel = Nivel.objects.first()
        situacao = Situacao.objects.first()
        return {
            "usuario-full_name": "Participante da Silva",
            "usuario-email": "participante@example.com",
            "dados-cpf": "529.982.247-25",
            "dados-modalidade_inscricao": "presencial",
            "dados-data_nascimento": "1990-05-12",
            "dados-telefone": "(82) 99999-9999",
            "dados-genero": EducadorGenero.objects.first().pk,
            "dados-cor_raca": CorRaca.objects.first().pk,
            "dados-estado_civil": EducadorEstadoCivil.objects.first().pk,
            "dados-representante_estado_undime_consed": "sim",
            "endereco-cep": "57000-000",
            "endereco-logradouro": "Rua da Inscrição",
            "endereco-numero": "100",
            "endereco-complemento": "",
            "endereco-bairro": "Centro",
            "endereco-estado": estado.pk,
            "endereco-cidade": cidade.pk,
            "formacao-TOTAL_FORMS": "1",
            "formacao-INITIAL_FORMS": "0",
            "formacao-MIN_NUM_FORMS": "0",
            "formacao-MAX_NUM_FORMS": "1000",
            "formacao-0-nivel": nivel.pk,
            "formacao-0-nome_curso": "Pedagogia",
            "formacao-0-instituicao": "Universidade de Teste",
            "formacao-0-situacao": situacao.pk,
            "formacao-0-modalidade": "",
            "formacao-0-ano_inicio": "2020",
            "formacao-0-ano_conclusao": "2024",
        }

    def academic_work_data(self):
        return {
            "trabalho-modalidade_apresentacao": Trabalho.ModalidadeApresentacao.ONLINE,
            "trabalho-eixo_proposta": str(
                EixoProposta.objects.get(
                    nome="Eixo 1: Planejamento com o Projeto Didático"
                ).pk
            ),
            "trabalho-resumo": "Relato acadêmico sobre saberes e práticas na EJA.",
            "trabalho-periodo_inicio": "2026-03-01",
            "trabalho-periodo_fim": "2026-03-10",
            "trabalho-turnos": "noite",
            "trabalho-duracao": "10 dias",
            "trabalho-carga_horaria": "20",
            "trabalho-caracterizacao_publico": "35 estudantes do primeiro ciclo da EJA.",
            "trabalho-objetivo_geral": "Fortalecer a alfabetização na EJA.",
            "trabalho-objetivos_especificos": "Desenvolver leitura e escrita contextualizadas.",
            "trabalho-desenvolvimento_metodologico": "Rodas de diálogo e oficinas.",
            "trabalho-consideracoes": "A ação ampliou a aprendizagem dos estudantes.",
            "trabalho-referencias": "FREIRE, Paulo. Pedagogia da autonomia.",
            "trabalho-aceitou_termo_relato": "on",
            "trabalho-aceitou_originalidade": "on",
            "evidencia-TOTAL_FORMS": "2",
            "evidencia-INITIAL_FORMS": "0",
            "evidencia-MIN_NUM_FORMS": "0",
            "evidencia-MAX_NUM_FORMS": "2",
            "evidencia-0-arquivo": SimpleUploadedFile(
                "evidencia.png",
                b"\x89PNG\r\n\x1a\nconteudo",
                content_type="image/png",
            ),
        }

    def create_programacao(self, modalidade, nome_sala, *, turno=None, data=None):
        return ProgramacaoSala.objects.create(
            sala=Sala.objects.create(nome=nome_sala),
            data=data or timezone.localdate(self.atividade.data_inicio),
            turno=turno or ProgramacaoSala.Turno.MANHA,
            modalidade=modalidade,
            link="https://example.com/sala" if modalidade == ProgramacaoSala.Modalidade.ONLINE else "",
            tematica=TematicaSala.objects.first(),
            descricao=f"Programação {modalidade}",
            quantidade_max_participantes=50,
        )

    def test_dashboard_shows_activity_with_open_registration(self):
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, self.atividade.titulo)
        self.assertContains(response, "Inscrever-se")
        self.assertContains(response, "google.com/maps/search/")
        self.assertContains(response, "Local do evento:")
        self.assertNotContains(response, "Acessar evento on-line")
        self.assertNotContains(response, self.atividade.link)

    def test_dashboard_activity_image(self):
        from io import BytesIO
        from PIL import Image
        from ..forms.atividade_form import AtividadeForm

        url = reverse("atividade_imagem", args=[self.atividade.pk])
        self.assertNotContains(self.client.get(reverse("dashboard")), url)
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            buffer = BytesIO()
            Image.new("RGB", (16, 9)).save(buffer, format="PNG")
            upload = SimpleUploadedFile("evento.png", buffer.getvalue(), "image/png")
            self.atividade.imagem = AtividadeForm().fields["imagem"].clean(upload)
            self.atividade.save()
            self.assertIn(url, str(AtividadeForm(instance=self.atividade)["imagem"]))
            self.assertContains(self.client.get(reverse("dashboard")), url)
            response = self.client.get(url)
            self.assertEqual(response["Content-Type"], "image/png")
            self.assertEqual(b"".join(response.streaming_content), buffer.getvalue())
            self.atividade.ativo = False
            self.atividade.save()
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_academic_work_uses_updated_proposal_fields(self):
        response = self.client.get(reverse("atividade_inscricao", args=[self.atividade.pk]))

        form = TrabalhoForm(required=True)
        self.assertEqual(form.fields["titulo"].label, "Título da proposta/prática")
        self.assertEqual(form.fields["titulo"].max_length, 200)
        self.assertTrue(form.fields["titulo"].required)
        self.assertEqual(form.fields["modalidade_apresentacao"].label, "Apresentação do trabalho")
        self.assertTrue(form.fields["modalidade_apresentacao"].required)
        self.assertEqual(
            list(form.fields["modalidade_apresentacao"].choices),
            [("", "---------"), ("online", "On-line"), ("presencial", "Presencial")],
        )
        self.assertEqual(form.fields["eixo_proposta"].label, "Eixo da proposta")
        self.assertEqual(form.fields["resumo"].label, "Apresentação")
        self.assertEqual(form.fields["resumo"].widget.attrs["maxlength"], 1100)
        self.assertEqual(
            form.fields["resumo"].widget.attrs["placeholder"],
            "justificativa dos conteúdo(s) abordado(s)",
        )
        self.assertTrue(form.fields["resumo"].required)
        self.assertTrue(form.fields["aceitou_termo_relato"].required)
        self.assertTrue(form.fields["aceitou_originalidade"].required)
        for field_name in (
            "periodo_inicio",
            "periodo_fim",
            "turnos",
            "duracao",
            "carga_horaria",
            "caracterizacao_publico",
            "objetivo_geral",
            "objetivos_especificos",
            "desenvolvimento_metodologico",
            "consideracoes",
            "referencias",
        ):
            with self.subTest(field_name=field_name):
                self.assertTrue(form.fields[field_name].required)
        self.assertEqual(form.fields["caracterizacao_publico"].widget.attrs["maxlength"], 500)
        self.assertEqual(form.fields["objetivo_geral"].widget.attrs["maxlength"], 300)
        self.assertEqual(form.fields["objetivos_especificos"].widget.attrs["maxlength"], 500)
        self.assertEqual(form.fields["desenvolvimento_metodologico"].widget.attrs["maxlength"], 6000)
        self.assertEqual(form.fields["consideracoes"].widget.attrs["maxlength"], 2000)
        self.assertEqual(form.fields["referencias"].widget.attrs["maxlength"], 1000)
        self.assertNotIn("deseja_participar_publicacao", form.fields)
        self.assertNotIn("palavras_chave", form.fields)
        self.assertNotContains(response, "1100 caracteres")
        self.assertContains(
            response,
            'Título da proposta/prática <span class="text-danger">*</span>',
            html=True,
        )
        self.assertContains(
            response,
            'Apresentação <span class="text-danger">*</span>',
            html=True,
        )
        rendered_form = response.content.decode()
        self.assertLess(
            rendered_form.index("id_trabalho-modalidade_apresentacao"),
            rendered_form.index("id_trabalho-eixo_proposta"),
        )
        self.assertNotContains(response, "Palavras-chave")
        self.assertNotContains(response, "Tenho interesse em participar da publicação")
        self.assertContains(response, "TERMO DE USO DE IMAGEM E DO RELATO")
        self.assertContains(response, "TERMO DE CESSÃO DE DIREITOS AUTORAIS")
        self.assertContains(response, "DECLARAÇÃO DE ORIGINALIDADE")
        self.assertContains(response, "SOBRE O USO DE INTELIGÊNCIA ARTIFICIAL")
        self.assertContains(response, "EVIDÊNCIAS")
        self.assertContains(response, "até 2 fotos de evidência", html=False)
        self.assertLess(
            response.content.decode().index("id_trabalho-referencias"),
            response.content.decode().index("EVIDÊNCIAS"),
        )
        self.assertContains(
            response,
            "Declaro CIÊNCIA e CONCORDÂNCIA com os 3 (três) termos acima, sobre uso de imagem, cessão de direitos autorais e declaração de originalidade.",
            count=1,
        )
        self.assertContains(
            response,
            "https://sig-arq.ufpb.br/arquivos/2025189036a9a38041387d66209cac73d/Resoluo_Consepe_n_57.2025.pdf",
        )

    def test_proposal_axis_is_required_only_for_online_presentations(self):
        common_data = {
            "titulo": "Proposta de alfabetização",
            "resumo": "Apresentação da proposta.",
            "periodo_inicio": "2026-03-01",
            "periodo_fim": "2026-03-10",
            "turnos": ["noite"],
            "duracao": "10 dias",
            "carga_horaria": "20",
            "caracterizacao_publico": "35 estudantes do primeiro ciclo.",
            "objetivo_geral": "Fortalecer a alfabetização.",
            "objetivos_especificos": "Desenvolver leitura e escrita.",
            "desenvolvimento_metodologico": "Rodas de diálogo e oficinas.",
            "consideracoes": "A ação ampliou a aprendizagem.",
            "referencias": "FREIRE, Paulo. Pedagogia da autonomia.",
            "aceitou_termo_relato": "on",
            "aceitou_originalidade": "on",
        }
        online_form = TrabalhoForm(
            data=common_data | {"modalidade_apresentacao": Trabalho.ModalidadeApresentacao.ONLINE},
            files={
                "arquivo": SimpleUploadedFile(
                    "online.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                )
            },
            required=True,
        )
        presencial_form = TrabalhoForm(
            data=common_data
            | {"modalidade_apresentacao": Trabalho.ModalidadeApresentacao.PRESENCIAL},
            files={
                "arquivo": SimpleUploadedFile(
                    "presencial.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                )
            },
            required=True,
        )

        self.assertFalse(online_form.is_valid())
        self.assertIn("eixo_proposta", online_form.errors)
        self.assertTrue(presencial_form.is_valid(), presencial_form.errors)

    def test_activity_modality_validates_required_access_information(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.ONLINE
        self.atividade.local = ""
        self.atividade.full_clean()

        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.local = ""
        with self.assertRaises(ValidationError) as error:
            self.atividade.full_clean()
        self.assertIn("local", error.exception.message_dict)

    def test_registration_page_links_address_to_maps(self):
        response = self.client.get(reverse("atividade_inscricao", args=[self.atividade.pk]))
        self.assertContains(response, "Inscrição em evento")
        self.assertContains(response, "TERMO DE USO DE IMAGEM E DO RELATO")
        self.assertContains(response, "TERMO DE CESSÃO DE DIREITOS AUTORAIS")
        self.assertContains(response, "Continuar")
        self.assertContains(response, "Deseja cadastrar um trabalho neste evento?")
        self.assertContains(response, 'data-registration-step="modalidade"')
        self.assertContains(response, "Etapa 2")
        self.assertContains(response, 'data-registration-step="decisao"')
        self.assertContains(response, "Etapa 3")
        self.assertContains(response, 'data-registration-step="trabalho"')
        self.assertContains(response, "Etapa 4")
        self.assertContains(response, "Primeiro selecione a modalidade de participação")
        self.assertContains(response, "data-registration-modality-continue hidden")
        self.assertContains(response, 'data-work-choice="yes"')
        self.assertContains(response, 'data-work-choice="no"')
        self.assertContains(response, 'data-registration-finish hidden')
        self.assertContains(response, 'data-registration-submit hidden')
        self.assertContains(response, "Autores e coautores")
        self.assertContains(response, "Indique um autor na ordem 1")
        self.assertContains(response, 'for="coauthor-search">Buscar autor ou coautor</label>', count=1)
        self.assertContains(response, 'class="coauthor-row" hidden')
        self.assertContains(response, "Abrir endereço no Google Maps")
        self.assertContains(response, "Auditório central")
        self.assertContains(response, "Acessar link do evento")
        self.assertContains(response, self.atividade.link)
        self.assertContains(response, "Modalidade de participação")
        self.assertContains(response, "Selecione a modalidade de participação")
        self.assertContains(
            response,
            '<option value="" selected>Selecione a modalidade de participação</option>',
            html=True,
        )
        self.assertContains(response, "Presencial")
        self.assertContains(response, "Salvar e continuar depois")

    def test_google_maps_link_in_local_is_opened_directly(self):
        self.atividade.local = "https://maps.app.goo.gl/nnyHA1yVHSxauqMU7"
        self.atividade.save(update_fields=("local",))

        response = self.client.get(reverse("atividade_inscricao", args=[self.atividade.pk]))
        dashboard = self.client.get(reverse("dashboard"))

        self.assertContains(
            response,
            'href="https://maps.app.goo.gl/nnyHA1yVHSxauqMU7"',
        )
        self.assertContains(response, "Abrir no Google Maps")
        self.assertContains(dashboard, "Local do evento:")
        self.assertContains(dashboard, "Abrir no Google Maps")

    def test_event_displays_address_before_maps_link(self):
        self.atividade.endereco = "Littoral Hotel — Av. Cabo Branco, 2172"
        self.atividade.local = "https://maps.app.goo.gl/nnyHA1yVHSxauqMU7"
        self.atividade.save(update_fields=("endereco", "local"))

        for url in (reverse("dashboard"), reverse("atividade_inscricao", args=[self.atividade.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, self.atividade.endereco)
                self.assertContains(response, "Link Local do evento:")
                self.assertContains(response, 'href="https://maps.app.goo.gl/nnyHA1yVHSxauqMU7"')
                content = response.content.decode()
                self.assertLess(content.index(self.atividade.endereco), content.index("Link Local do evento:"))

    def test_presential_event_accepts_address_without_maps_link(self):
        self.atividade.endereco = "Auditório central"
        self.atividade.local = ""
        self.atividade.full_clean()
        self.atividade.save(update_fields=("endereco", "local"))
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "<strong>Local:</strong> Auditório central", html=True)
        self.assertNotContains(response, "Link Local do evento:")

    def test_user_can_save_incomplete_registration_and_resume_it(self):
        url = reverse("atividade_inscricao", args=[self.atividade.pk])
        response = self.client.post(
            url,
            {
                "acao": "salvar_rascunho",
                "etapa_atual": "pessoal",
                "usuario-full_name": "Nome ainda incompleto",
                "usuario-email": "participante@example.com",
                "dados-cpf": "529.982",
                "endereco-logradouro": "Rua iniciada",
                "formacao-TOTAL_FORMS": "1",
                "formacao-INITIAL_FORMS": "0",
                "formacao-MIN_NUM_FORMS": "0",
                "formacao-MAX_NUM_FORMS": "1000",
                "formacao-0-nome_curso": "Pedagogia em andamento",
            },
            follow=True,
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.assertContains(response, "Rascunho salvo")
        self.assertContains(response, "Continuar inscrição")
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade, usuario=self.user).exists())
        rascunho = RascunhoInscricao.objects.get(
            atividade=self.atividade,
            usuario=self.user,
        )
        self.assertEqual(rascunho.dados["usuario-full_name"], ["Nome ainda incompleto"])
        self.assertEqual(rascunho.dados["endereco-logradouro"], ["Rua iniciada"])

        resumed = self.client.get(url)
        self.assertEqual(resumed.context["dados_rascunho"], rascunho.dados)
        self.assertEqual(resumed.context["active_tab"], "pessoal")
        self.assertContains(resumed, "registration-draft-data")

    def test_finishing_registration_removes_saved_draft(self):
        RascunhoInscricao.objects.create(
            atividade=self.atividade,
            usuario=self.user,
            dados={"usuario-full_name": ["Nome temporário"]},
        )

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data() | {"acao": "inscrever"},
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.assertFalse(
            RascunhoInscricao.objects.filter(
                atividade=self.atividade,
                usuario=self.user,
            ).exists()
        )
    def test_user_selects_modality_when_activity_accepts_online_and_in_person(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=("modalidade",))
        url = reverse("atividade_inscricao", args=[self.atividade.pk])

        page = self.client.get(url)
        response = self.client.post(
            url,
            self.personal_data() | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": "online",
            },
        )

        self.assertContains(page, "On-line")
        self.assertContains(page, "Presencial")
        self.assertRedirects(response, reverse("dashboard"))
        inscricao = Inscricao.objects.get(atividade=self.atividade, usuario=self.user)
        self.assertEqual(inscricao.modalidade, Inscricao.Modalidade.ONLINE)
        self.assertIsNone(inscricao.alterado_em)
        self.client.post(url, self.personal_data() | {
            "acao": "inscrever", "dados-modalidade_inscricao": "online",
        })
        inscricao.refresh_from_db()
        self.assertIsNone(inscricao.alterado_em)
        response_alterada = self.client.post(url, self.personal_data() | {
            "acao": "inscrever", "dados-modalidade_inscricao": "presencial",
        })
        self.assertRedirects(response_alterada, reverse("dashboard"))
        inscricao.refresh_from_db()
        self.assertIsNotNone(inscricao.alterado_em)

    def test_registration_shows_programs_by_modality_and_saves_multiple_choices(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=("modalidade",))
        online_um = self.create_programacao(ProgramacaoSala.Modalidade.ONLINE, "Sala virtual 1")
        online_dois = self.create_programacao(
            ProgramacaoSala.Modalidade.ONLINE,
            "Sala virtual 2",
            turno=ProgramacaoSala.Turno.TARDE,
            data=timezone.localdate(self.atividade.data_inicio) + timedelta(days=1),
        )
        presencial = self.create_programacao(ProgramacaoSala.Modalidade.PRESENCIAL, "Auditório 1")
        online_um.descricao = 'Descrição da sala com <conteúdo> & "informações".'
        online_um.save(update_fields=("descricao",))
        self.atividade.programacoes.set((online_um, online_dois, presencial))
        url = reverse("atividade_inscricao", args=[self.atividade.pk])

        page = self.client.get(url)
        response = self.client.post(
            url,
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": Inscricao.Modalidade.ONLINE,
                "dados-programacoes": [str(online_um.pk), str(online_dois.pk)],
            },
        )

        self.assertContains(page, "Selecione as ATIVIDADES das quais você participará:")
        self.assertContains(
            page,
            "Selecione pelo menos uma sala da modalidade escolhida.",
        )
        self.assertContains(page, 'class="program-card-content"', count=3)
        self.assertContains(page, 'data-descricao="Descrição da sala com &lt;conteúdo&gt; &amp; &quot;informações&quot;."')
        self.assertContains(page, 'id="registration-program-details-modal"')
        self.assertNotContains(page, 'data-descricao="Descrição da sala com <conteúdo>')
        self.assertContains(page, 'data-registration-programs-count')
        self.assertContains(page, 'name="dados-programacoes"', count=3)
        self.assertContains(page, 'data-modalidade="online"', count=2)
        self.assertContains(page, 'data-modalidade="presencial"', count=1)
        self.assertNotContains(page, 'data-registration-program-theme-filter')
        self.assertContains(page, 'data-registration-program-date-filter')
        self.assertNotContains(page, 'class="program-card-theme"')
        self.assertContains(page, f'data-tematica="{online_um.tematica_id}"', count=3)
        self.assertContains(page, f'data-data="{online_um.data:%Y-%m-%d}"', count=2)
        self.assertContains(page, f'data-data="{online_dois.data:%Y-%m-%d}"', count=1)
        self.assertContains(page, 'data-turno="manha"', count=2)
        self.assertContains(page, 'data-turno="tarde"', count=1)
        self.assertRedirects(response, reverse("dashboard"))
        inscricao = Inscricao.objects.get(atividade=self.atividade, usuario=self.user)
        self.assertQuerySetEqual(
            inscricao.programacoes.order_by("pk"),
            [online_um, online_dois],
        )

    def test_registration_requires_modality_and_program(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=("modalidade",))
        online = self.create_programacao(
            ProgramacaoSala.Modalidade.ONLINE,
            "Sala virtual obrigatória",
        )
        online_tarde = self.create_programacao(
            ProgramacaoSala.Modalidade.ONLINE,
            "Sala virtual obrigatória à tarde",
            turno=ProgramacaoSala.Turno.TARDE,
        )
        self.atividade.programacoes.add(online, online_tarde)
        url = reverse("atividade_inscricao", args=[self.atividade.pk])

        page = self.client.get(url)
        invalid_response = self.client.post(
            url,
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": "",
            },
        )
        valid_response = self.client.post(
            url,
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": Inscricao.Modalidade.ONLINE,
                "dados-programacoes": [str(online.pk), str(online_tarde.pk)],
            },
        )

        self.assertContains(page, "Modalidade de participação")
        self.assertContains(page, "Selecione a modalidade de participação")
        self.assertContains(page, "Selecione a modalidade para visualizar as salas disponíveis.")
        self.assertContains(page, 'id="registration-program-required-modal"')
        self.assertContains(page, "Seleção necessária")
        self.assertContains(page, "Entendi")
        self.assertContains(page, "Modalidade de participação <span class=\"text-danger\">*</span>")
        self.assertEqual(invalid_response.status_code, 200)
        self.assertFormError(
            invalid_response.context["dados_form"],
            "modalidade_inscricao",
            "Selecione a modalidade de participação.",
        )
        self.assertFormError(
            invalid_response.context["dados_form"],
            "programacoes",
            "Selecione pelo menos uma sala disponível.",
        )
        self.assertEqual(invalid_response.context["active_tab"], "modalidade")
        self.assertRedirects(valid_response, reverse("dashboard"))
        inscricao = Inscricao.objects.get(atividade=self.atividade, usuario=self.user)
        self.assertEqual(inscricao.modalidade, Inscricao.Modalidade.ONLINE)
        self.assertQuerySetEqual(
            inscricao.programacoes.order_by("pk"),
            [online, online_tarde],
        )

    def test_registration_allows_single_shift_for_both_modalities(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.permite_submissao = False
        self.atividade.save(update_fields=("modalidade", "permite_submissao"))
        programacoes_por_modalidade = {}
        for modalidade, nome in (
            (ProgramacaoSala.Modalidade.ONLINE, "Sala on-line"),
            (ProgramacaoSala.Modalidade.PRESENCIAL, "Sala presencial"),
        ):
            manha = self.create_programacao(
                modalidade,
                f"{nome} pela manhã",
            )
            tarde = self.create_programacao(
                modalidade,
                f"{nome} à tarde",
                turno=ProgramacaoSala.Turno.TARDE,
            )
            programacoes_por_modalidade[modalidade] = (manha, tarde)
            self.atividade.programacoes.add(manha, tarde)

        url = reverse("atividade_inscricao", args=[self.atividade.pk])
        for modalidade in (
            ProgramacaoSala.Modalidade.ONLINE,
            ProgramacaoSala.Modalidade.PRESENCIAL,
        ):
            for programacao in programacoes_por_modalidade[modalidade]:
                with self.subTest(
                    modalidade=modalidade,
                    turno=programacao.turno,
                ):
                    response = self.client.post(
                        url,
                        self.personal_data()
                        | {
                            "acao": "inscrever",
                            "dados-modalidade_inscricao": modalidade,
                            "dados-programacoes": [str(programacao.pk)],
                        },
                    )

                    self.assertRedirects(response, reverse("dashboard"))
                    inscricao = Inscricao.objects.get(
                        atividade=self.atividade, usuario=self.user
                    )
                    self.assertEqual(inscricao.modalidade, modalidade)
                    self.assertQuerySetEqual(inscricao.programacoes.all(), [programacao])
                    inscricao.delete()

    def test_registration_rejects_program_from_another_modality(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=("modalidade",))
        online = self.create_programacao(ProgramacaoSala.Modalidade.ONLINE, "Sala virtual 3")
        presencial = self.create_programacao(
            ProgramacaoSala.Modalidade.PRESENCIAL,
            "Auditório 2",
            turno=ProgramacaoSala.Turno.TARDE,
        )
        self.atividade.programacoes.add(online, presencial)

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": Inscricao.Modalidade.ONLINE,
                "dados-programacoes": [str(online.pk), str(presencial.pk)],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["dados_form"],
            "programacoes",
            "Selecione somente salas da modalidade de participação escolhida.",
        )
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade).exists())

    def test_registration_accepts_two_programs_in_the_same_date_and_shift(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=("modalidade",))
        online = self.create_programacao(ProgramacaoSala.Modalidade.ONLINE, "Sala virtual 4")
        online_dois = self.create_programacao(
            ProgramacaoSala.Modalidade.ONLINE,
            "Sala virtual 5",
        )
        self.atividade.programacoes.add(online, online_dois)

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": Inscricao.Modalidade.ONLINE,
                "dados-programacoes": [str(online.pk), str(online_dois.pk)],
            },
        )

        self.assertRedirects(response, reverse("dashboard"))
        inscricao = Inscricao.objects.get(atividade=self.atividade)
        self.assertCountEqual(inscricao.programacoes.all(), [online, online_dois])

    def test_registration_excludes_public_programs(self):
        modalidade = ProgramacaoSala.Modalidade.ONLINE
        sala = self.create_programacao(modalidade, "Sala com inscrição")
        publica = self.create_programacao(modalidade, "Sala pública")
        publica.publica = True
        publica.save(update_fields=["publica"])
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=["modalidade"])
        self.atividade.programacoes.add(sala, publica)

        response = self.client.get(reverse("atividade_inscricao", args=[self.atividade.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sala com inscrição")
        self.assertNotContains(response, "Sala pública")
        campo = response.context["dados_form"].fields["programacoes"]
        with self.assertRaisesMessage(ValidationError, "não é uma das escolhas disponíveis"):
            campo.clean([str(publica.pk)])

    def test_only_online_programs_can_be_public(self):
        sala = self.create_programacao(ProgramacaoSala.Modalidade.PRESENCIAL, "Sala presencial")
        sala.publica = True

        with self.assertRaises(ValidationError) as error:
            sala.full_clean()
        self.assertIn("publica", error.exception.message_dict)

        sala.modalidade = ProgramacaoSala.Modalidade.ONLINE
        sala.full_clean()

    def test_registration_rejects_program_not_available_in_activity(self):
        externa = self.create_programacao(ProgramacaoSala.Modalidade.PRESENCIAL, "Sala externa")

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data()
            | {"acao": "inscrever", "dados-programacoes": [str(externa.pk)]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "não é uma das escolhas disponíveis",
            response.context["dados_form"].errors["programacoes"][0],
        )
        self.assertEqual(response.context["active_tab"], "modalidade")
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade).exists())

    def test_disabled_meals_hidden_and_rejected(self):
        refeicao = Refeicao.objects.create(
            atividade=self.atividade,
            tipo=Refeicao.Tipo.ALMOCO,
            data=timezone.localdate(self.atividade.data_inicio),
            horario="12:00",
        )
        url = reverse("atividade_inscricao", args=[self.atividade.pk])
        self.assertNotContains(self.client.get(url), "Escolha as refeições")
        response = self.client.post(
            url,
            self.personal_data() | {"acao": "inscrever", "dados-refeicoes": [str(refeicao.pk)]},
        )
        self.assertIn("refeicoes", response.context["dados_form"].errors)
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade).exists())

    def test_user_can_select_multiple_available_meals(self):
        self.atividade.permite_refeicoes = True
        self.atividade.save(update_fields=["permite_refeicoes"])
        data_refeicao = timezone.localdate(self.atividade.data_inicio)
        cafe = Refeicao.objects.create(
            atividade=self.atividade,
            tipo=Refeicao.Tipo.CAFE_DA_MANHA,
            data=data_refeicao,
            horario="08:00",
        )
        almoco = Refeicao.objects.create(
            atividade=self.atividade,
            tipo=Refeicao.Tipo.ALMOCO,
            data=data_refeicao,
            horario="12:00",
        )
        url = reverse("atividade_inscricao", args=[self.atividade.pk])

        page = self.client.get(url)
        response = self.client.post(
            url,
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-refeicoes": [str(cafe.pk), str(almoco.pk)],
            },
        )

        self.assertContains(page, "Escolha as refeições")
        self.assertContains(
            page,
            "Escolha as suas refeições (serão disponibilizadas gratuitamente durante o evento).",
        )
        self.assertContains(
            page,
            "Ressaltamos que a participação no evento ocorrerá com custeio sob "
            "responsabilidade de cada participante.",
        )
        self.assertContains(page, "Café da manhã")
        self.assertContains(page, "Almoço")
        self.assertRedirects(response, reverse("dashboard"))
        inscricao = Inscricao.objects.get(atividade=self.atividade, usuario=self.user)
        self.assertQuerySetEqual(
            inscricao.refeicoes.order_by("pk"),
            [cafe, almoco],
        )
        self.assertContains(page, 'type="checkbox" name="dados-refeicoes"', count=2)

    def test_registration_rejects_meal_from_another_activity(self):
        outra_atividade = Atividade.objects.create(
            tipo_id=Atividade.Tipo.EVENTO,
            titulo="Outro evento",
            descricao="Evento com refeição própria.",
            local="Outro auditório",
            data_inicio=self.atividade.data_inicio,
            data_fim=self.atividade.data_fim,
            inscricoes_fim=self.atividade.inscricoes_fim,
        )
        self.atividade.permite_refeicoes = True
        self.atividade.save(update_fields=["permite_refeicoes"])
        refeicao_externa = Refeicao.objects.create(
            atividade=outra_atividade,
            tipo=Refeicao.Tipo.JANTAR,
            data=timezone.localdate(outra_atividade.data_inicio),
            horario="19:00",
        )

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data()
            | {"acao": "inscrever", "dados-refeicoes": [str(refeicao_externa.pk)]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "não é uma das escolhas disponíveis",
            response.context["dados_form"].errors["refeicoes"][0],
        )
        self.assertEqual(response.context["active_tab"], "modalidade")
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade).exists())

    def test_online_registration_cannot_select_meal(self):
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=("modalidade",))
        self.atividade.permite_refeicoes = True
        self.atividade.save(update_fields=["permite_refeicoes"])
        refeicao = Refeicao.objects.create(
            atividade=self.atividade,
            tipo=Refeicao.Tipo.LANCHE,
            data=timezone.localdate(self.atividade.data_inicio),
            horario="15:00",
        )

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": "online",
                "dados-refeicoes": [str(refeicao.pk)],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["dados_form"],
            "refeicoes",
            "A seleção de refeições está disponível somente para a modalidade presencial.",
        )
        self.assertEqual(response.context["active_tab"], "modalidade")
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade).exists())

    def test_registration_rejects_modality_not_offered_by_activity(self):
        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data() | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": "online",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["dados_form"],
            "modalidade_inscricao",
            "Faça uma escolha válida. online não é uma das escolhas disponíveis.",
        )
        self.assertEqual(response.context["active_tab"], "modalidade")
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade, usuario=self.user).exists())

    def test_registration_step_one_shows_all_profile_fields(self):
        response = self.client.get(reverse("atividade_inscricao", args=[self.atividade.pk]))

        self.assertContains(response, "Confirme os dados do seu perfil")
        self.assertContains(response, 'id="id_dados-nome_social"')
        self.assertContains(response, 'id="id_dados-genero"')
        self.assertContains(response, 'id="id_dados-cor_raca"')
        self.assertContains(response, 'id="id_dados-estado_civil"')
        self.assertContains(response, 'id="id_dados-representante_estado_undime_consed_0"')
        self.assertContains(response, 'id="id_dados-representante_estado_undime_consed_1"')
        self.assertContains(
            response,
            '<span class="form-label" id="representante-estado-label">Você é representante do Estado pela Undime ou pelo Consed? <span class="text-danger">*</span></span>',
            html=True,
        )
        self.assertContains(
            response,
            'type="radio" name="dados-representante_estado_undime_consed"',
            count=2,
        )
        self.assertContains(response, 'value="sim"')
        self.assertContains(response, 'value="nao"')
        self.assertContains(response, 'id="id_endereco-cep"')
        self.assertContains(response, 'id="id_endereco-logradouro"')
        self.assertContains(response, 'id="id_endereco-estado"')
        self.assertContains(response, 'id="id_endereco-cidade"')
        self.assertContains(response, "Selecione primeiro a UF para carregar os municípios.")
        self.assertEqual(
            response.context["endereco_form"].fields["estado"].queryset.count(),
            27,
        )
        self.assertContains(response, "Formação acadêmica")
        self.assertContains(response, "Adicionar formação")
        self.assertContains(response, 'id="id_formacao-TOTAL_FORMS"')

    def test_registration_requires_undime_or_consed_representative_answer(self):
        data = self.personal_data() | {"acao": "inscrever"}
        data.pop("dados-representante_estado_undime_consed")

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            data,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["dados_form"],
            "representante_estado_undime_consed",
            "Informe se você representa o Estado pela Undime ou pelo Consed.",
        )
        self.assertFalse(
            Inscricao.objects.filter(atividade=self.atividade, usuario=self.user).exists()
        )

    def test_registration_saves_negative_undime_or_consed_representative_answer(self):
        data = self.personal_data() | {
            "acao": "inscrever",
            "dados-representante_estado_undime_consed": "nao",
        }

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            data,
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.user.educador.refresh_from_db()
        self.assertIs(self.user.educador.representante_estado_undime_consed, False)

    def test_registration_prefills_saved_undime_or_consed_answer_on_edit(self):
        url = reverse("atividade_inscricao", args=[self.atividade.pk])
        response = self.client.post(
            url,
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-representante_estado_undime_consed": "sim",
            },
        )

        self.assertRedirects(response, reverse("dashboard"))
        edit_page = self.client.get(url)
        self.assertEqual(
            edit_page.context["dados_form"]["representante_estado_undime_consed"].value(),
            "sim",
        )
        self.assertContains(
            edit_page,
            'value="sim" id="id_dados-representante_estado_undime_consed_0" required checked',
        )

        response = self.client.post(
            url,
            self.personal_data()
            | {
                "acao": "atualizar",
                "dados-representante_estado_undime_consed": "nao",
            },
        )

        self.assertRedirects(response, reverse("dashboard"))
        edit_page = self.client.get(url)
        self.assertEqual(
            edit_page.context["dados_form"]["representante_estado_undime_consed"].value(),
            "nao",
        )
        self.assertContains(
            edit_page,
            'value="nao" id="id_dados-representante_estado_undime_consed_1" required checked',
        )

    def test_registration_prefills_existing_address_and_city_options(self):
        estado = Estado.objects.get(sigla="AL")
        cidade = Cidade.objects.filter(estado=estado).first()
        Endereco.objects.create(
            educador=self.user.educador,
            cep="57000000",
            logradouro="Rua já cadastrada",
            numero="10",
            bairro="Centro",
            cidade=cidade,
        )

        response = self.client.get(reverse("atividade_inscricao", args=[self.atividade.pk]))

        endereco_form = response.context["endereco_form"]
        self.assertEqual(endereco_form.instance.cidade, cidade)
        self.assertIn(cidade, endereco_form.fields["cidade"].queryset)
        self.assertContains(response, "Rua já cadastrada")
        self.assertContains(response, cidade.nome_cidade)

    def test_registration_prefills_existing_personal_data_and_academic_formation(self):
        self.user.first_name = "Maria"
        self.user.last_name = "Educadora"
        self.user.email = "maria@example.com"
        self.user.save(update_fields=("first_name", "last_name", "email"))
        educador = self.user.educador
        educador.nome_social = "Maria Social"
        educador.cpf = "52998224725"
        educador.data_nascimento = "1985-03-20"
        educador.telefone = "(82) 98888-7777"
        educador.genero = EducadorGenero.objects.first()
        educador.cor_raca = CorRaca.objects.first()
        educador.estado_civil = EducadorEstadoCivil.objects.first()
        educador.save()
        formacao = Formacao.objects.create(
            educador=educador,
            nivel=Nivel.objects.first(),
            nome_curso="Letras",
            instituicao="Universidade Federal",
            situacao=Situacao.objects.first(),
            ano_inicio=2015,
        )

        response = self.client.get(reverse("atividade_inscricao", args=[self.atividade.pk]))

        self.assertEqual(response.context["user_form"]["full_name"].value(), "Maria Educadora")
        self.assertEqual(response.context["user_form"]["email"].value(), "maria@example.com")
        self.assertEqual(response.context["dados_form"]["nome_social"].value(), "Maria Social")
        self.assertEqual(response.context["dados_form"]["cpf"].value(), "52998224725")
        self.assertEqual(response.context["dados_form"]["telefone"].value(), "(82) 98888-7777")
        self.assertEqual(response.context["formacao_formset"].forms[0].instance, formacao)
        self.assertContains(response, "Universidade Federal")

    def test_registration_saves_address_and_academic_formation_in_profile(self):
        estado = Estado.objects.get(sigla="AL")
        cidade = Cidade.objects.filter(estado=estado).first()
        nivel = Nivel.objects.first()
        situacao = Situacao.objects.first()
        modalidade = Modalidade.objects.first()
        data = self.personal_data() | {
            "acao": "inscrever",
            "dados-nome_social": "Nome Social",
            "endereco-cep": "57000-000",
            "endereco-logradouro": "Rua da Formação",
            "endereco-numero": "25",
            "endereco-complemento": "Casa",
            "endereco-bairro": "Centro",
            "endereco-estado": estado.pk,
            "endereco-cidade": cidade.pk,
            "formacao-TOTAL_FORMS": "1",
            "formacao-INITIAL_FORMS": "0",
            "formacao-MIN_NUM_FORMS": "0",
            "formacao-MAX_NUM_FORMS": "1000",
            "formacao-0-nivel": nivel.pk,
            "formacao-0-nome_curso": "Pedagogia",
            "formacao-0-instituicao": "Universidade de Teste",
            "formacao-0-situacao": situacao.pk,
            "formacao-0-modalidade": modalidade.pk,
            "formacao-0-ano_inicio": "2020",
            "formacao-0-ano_conclusao": "2024",
        }

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            data,
        )

        self.assertRedirects(response, reverse("dashboard"))
        educador = self.user.educador
        educador.refresh_from_db()
        self.assertEqual(educador.nome_social, "Nome Social")
        self.assertIs(educador.representante_estado_undime_consed, True)
        endereco = Endereco.objects.get(educador=educador)
        self.assertEqual(endereco.cep, "57000000")
        self.assertEqual(endereco.cidade, cidade)
        formacao = Formacao.objects.get(educador=educador)
        self.assertEqual(formacao.nome_curso, "Pedagogia")
        self.assertEqual(formacao.instituicao, "Universidade de Teste")

    def test_coauthor_search_finds_registered_user(self):
        response = self.client.get(reverse("buscar_coautores"), {"q": "Pessoa Coautora"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["id"], self.coauthor_user.pk)

    def test_authorship_search_finds_submitter_by_cpf(self):
        educador = self.user.educador
        educador.cpf = "52998224725"
        educador.save(update_fields=("cpf",))

        response = self.client.get(reverse("buscar_coautores"), {"q": "529.982.247-25"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["id"], self.user.pk)

    def test_authorship_requires_one_author_and_sequential_order(self):
        base_data = {
            "coautor-TOTAL_FORMS": "2",
            "coautor-INITIAL_FORMS": "0",
            "coautor-MIN_NUM_FORMS": "0",
            "coautor-MAX_NUM_FORMS": "1000",
            "coautor-0-usuario": str(self.user.pk),
            "coautor-0-papel": Coautor.Papel.COAUTOR,
            "coautor-0-ordem": "1",
            "coautor-1-usuario": str(self.coauthor_user.pk),
            "coautor-1-papel": Coautor.Papel.COAUTOR,
            "coautor-1-ordem": "2",
        }
        without_author = CoautorFormSet(
            data=base_data,
            instance=Trabalho(),
            prefix="coautor",
        )
        valid_authorship = CoautorFormSet(
            data=base_data | {"coautor-0-papel": Coautor.Papel.AUTOR},
            instance=Trabalho(),
            prefix="coautor",
        )

        self.assertFalse(without_author.is_valid())
        self.assertIn("Informe exatamente um autor", str(without_author.non_form_errors()))
        self.assertTrue(valid_authorship.is_valid(), valid_authorship.errors)

    def test_user_can_finish_simple_registration_only_once(self):
        data = self.personal_data() | {"acao": "inscrever"}
        first = self.client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), data)
        second = self.client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), data)
        self.assertRedirects(first, reverse("dashboard"))
        self.assertRedirects(second, reverse("dashboard"))
        self.assertEqual(Inscricao.objects.filter(atividade=self.atividade, usuario=self.user).count(), 1)
        self.user.refresh_from_db()
        self.assertEqual(self.user.get_full_name(), "Participante da Silva")
        self.assertEqual(self.user.educador.cpf, "52998224725")

    def test_registration_requires_demographic_and_address_fields(self):
        data = self.personal_data() | {"acao": "inscrever"}
        required_fields = (
            "dados-genero",
            "dados-cor_raca",
            "dados-estado_civil",
            "endereco-cep",
            "endereco-logradouro",
            "endereco-numero",
            "endereco-bairro",
            "endereco-estado",
            "endereco-cidade",
        )
        for field_name in required_fields:
            data.pop(field_name)

        response = self.client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), data)

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["dados_form"], "genero", "Este campo é obrigatório.")
        self.assertFormError(response.context["dados_form"], "cor_raca", "Este campo é obrigatório.")
        self.assertFormError(response.context["dados_form"], "estado_civil", "Este campo é obrigatório.")
        for field_name in ("cep", "logradouro", "numero", "bairro", "estado", "cidade"):
            self.assertFormError(
                response.context["endereco_form"],
                field_name,
                "Este campo é obrigatório.",
            )
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade, usuario=self.user).exists())

    def test_registration_allows_empty_address_complement(self):
        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            self.personal_data() | {"acao": "inscrever", "endereco-complemento": ""},
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(self.user.educador.endereco.complemento, "")

    def test_registration_requires_at_least_one_academic_formation(self):
        data = self.personal_data() | {
            "acao": "inscrever",
            "formacao-TOTAL_FORMS": "0",
        }
        for field_name in tuple(data):
            if field_name.startswith("formacao-0-"):
                data.pop(field_name)

        response = self.client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Adicione pelo menos uma formação acadêmica.")
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade, usuario=self.user).exists())

    def test_registered_user_can_edit_and_cancel_from_dashboard_during_registration_period(self):
        inscricao = Inscricao.objects.create(atividade=self.atividade, usuario=self.user)

        response = self.client.get(reverse("dashboard"))

        self.assertContains(response, "Emitir comprovante de inscrição")
        self.assertContains(
            response,
            reverse("inscricao_comprovante", args=[self.atividade.pk]),
        )
        self.assertContains(response, "Editar inscrição")
        self.assertContains(response, "Cancelar inscrição")
        self.assertContains(
            response,
            reverse("atividade_inscricao_cancelar", args=[self.atividade.pk]),
        )

        comprovante = self.client.get(
            reverse("inscricao_comprovante", args=[self.atividade.pk])
        )
        conteudo = b"".join(comprovante.streaming_content)
        self.assertEqual(comprovante.status_code, 200)
        self.assertEqual(comprovante["Content-Type"], "application/pdf")
        self.assertIn(
            f'filename="comprovante-inscricao-{inscricao.pk}.pdf"',
            comprovante["Content-Disposition"],
        )
        self.assertTrue(conteudo.startswith(b"%PDF-"))

    def test_user_cannot_issue_another_users_registration_receipt(self):
        outro_usuario = get_user_model().objects.create_user(
            username="outra.pessoa@example.com",
            email="outra.pessoa@example.com",
            password="SenhaForte2026!",
        )
        Inscricao.objects.create(atividade=self.atividade, usuario=outro_usuario)

        response = self.client.get(
            reverse("inscricao_comprovante", args=[self.atividade.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_receipt_lists_programming_in_shift_order_with_optional_descriptions(self):
        from ..services.comprovante_inscricao import Paragraph, gerar_comprovante_inscricao

        tematica, _ = TematicaSala.objects.get_or_create(nome="Educação de Jovens e Adultos")
        inscricao = Inscricao.objects.create(atividade=self.atividade, usuario=self.user)
        data = timezone.localdate(self.atividade.data_inicio)
        modalidade = ProgramacaoSala.Modalidade.PRESENCIAL
        programacoes = [
            self.create_programacao(modalidade, "Sala do segundo dia", data=data + timedelta(days=1)),
            self.create_programacao(modalidade, "Sala da noite", turno=ProgramacaoSala.Turno.NOITE, data=data),
            self.create_programacao(modalidade, "Sala da tarde", turno=ProgramacaoSala.Turno.TARDE, data=data),
            self.create_programacao(modalidade, "Sala da manhã", turno=ProgramacaoSala.Turno.MANHA, data=data),
        ]
        for programacao, descricao in zip(
            programacoes, ("", "", "Oficina <prática> & debate\nAtividade em grupo", "   "),
        ):
            programacao.descricao = descricao
            programacao.tematica = tematica
            programacao.save(update_fields=["descricao", "tematica"])
        inscricao.programacoes.add(*programacoes)
        with patch("core.services.comprovante_inscricao.Paragraph", wraps=Paragraph) as paragraph:
            arquivo = gerar_comprovante_inscricao(inscricao)
        self.assertTrue(arquivo.read().startswith(b"%PDF-"))
        linhas = [
            call.args[0] for call in paragraph.call_args_list
            if call.args[0].startswith(("- ", "<b>Descrição:</b>"))
        ]
        self.assertEqual(linhas, [
            f"- {data:%d/%m/%Y} - {tematica.nome} (Manhã, Sala da manhã)",
            f"- {data:%d/%m/%Y} - {tematica.nome} (Tarde, Sala da tarde)",
            "<b>Descrição:</b> Oficina &lt;prática&gt; &amp; debate<br/>Atividade em grupo",
            f"- {data:%d/%m/%Y} - {tematica.nome} (Noite, Sala da noite)",
            f"- {data + timedelta(days=1):%d/%m/%Y} - {tematica.nome} (Manhã, Sala do segundo dia)",
        ])

    def test_user_can_update_registration_during_registration_period(self):
        Inscricao.objects.create(atividade=self.atividade, usuario=self.user)
        data = self.personal_data() | {
            "acao": "atualizar",
            "usuario-full_name": "Participante Atualizado",
        }

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            data,
            follow=True,
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.assertContains(response, "Sua inscrição foi atualizada com sucesso.")
        self.user.refresh_from_db()
        self.assertEqual(self.user.get_full_name(), "Participante Atualizado")

    def test_user_cannot_update_registration_after_registration_period(self):
        Inscricao.objects.create(atividade=self.atividade, usuario=self.user)
        self.atividade.inscricoes_fim = timezone.now() - timedelta(minutes=1)
        self.atividade.save(update_fields=("inscricoes_fim",))
        data = self.personal_data() | {
            "acao": "atualizar",
            "usuario-full_name": "Alteração fora do prazo",
        }

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]),
            data,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "As inscrições para esta atividade estão encerradas")
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.get_full_name(), "Alteração fora do prazo")

    def test_user_can_cancel_registration_during_registration_period(self):
        Inscricao.objects.create(atividade=self.atividade, usuario=self.user)
        url = reverse("atividade_inscricao_cancelar", args=[self.atividade.pk])

        confirmation = self.client.get(url)
        response = self.client.post(url, follow=True)

        self.assertContains(confirmation, "Deseja cancelar sua inscrição?")
        self.assertRedirects(response, reverse("dashboard"))
        self.assertContains(response, "Sua inscrição foi cancelada com sucesso.")
        self.assertFalse(
            Inscricao.objects.filter(atividade=self.atividade, usuario=self.user).exists()
        )

    def test_user_cannot_cancel_registration_after_registration_period(self):
        inscricao = Inscricao.objects.create(atividade=self.atividade, usuario=self.user)
        self.atividade.inscricoes_fim = timezone.now() - timedelta(minutes=1)
        self.atividade.save(update_fields=("inscricoes_fim",))
        url = reverse("atividade_inscricao_cancelar", args=[self.atividade.pk])

        dashboard = self.client.get(reverse("dashboard"))
        response = self.client.post(url, follow=True)

        self.assertNotContains(dashboard, "Editar inscrição")
        self.assertNotContains(dashboard, "Cancelar inscrição")
        self.assertRedirects(response, reverse("dashboard"))
        self.assertContains(response, "O período para cancelar esta inscrição está encerrado.")
        self.assertTrue(Inscricao.objects.filter(pk=inscricao.pk).exists())

    def test_work_submission_requires_a_real_pdf(self):
        data = self.personal_data() | self.academic_work_data() | {
            "acao": "submeter",
            "trabalho-titulo": "Saberes e práticas na EJA",
            "coautor-TOTAL_FORMS": "1",
            "coautor-INITIAL_FORMS": "0",
            "coautor-MIN_NUM_FORMS": "0",
            "coautor-MAX_NUM_FORMS": "1000",
            "coautor-0-nome": "Pessoa Coautora",
            "coautor-0-email": "coautora@example.com",
        }
        invalid = data | {
            "trabalho-arquivo": SimpleUploadedFile("trabalho.txt", b"texto", content_type="text/plain")
        }
        response = self.client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), invalid)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Trabalho.objects.exists())

    def test_work_submission_requires_at_least_one_evidence_image(self):
        data = self.personal_data() | self.academic_work_data()
        data.pop("evidencia-0-arquivo")
        data.update(
            {
                "acao": "submeter",
                "trabalho-titulo": "Saberes e práticas na EJA",
                "trabalho-arquivo": SimpleUploadedFile(
                    "trabalho.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                ),
                "coautor-TOTAL_FORMS": "1",
                "coautor-INITIAL_FORMS": "0",
                "coautor-MIN_NUM_FORMS": "0",
                "coautor-MAX_NUM_FORMS": "1000",
                "coautor-0-usuario": str(self.user.pk),
                "coautor-0-papel": Coautor.Papel.AUTOR,
                "coautor-0-ordem": "1",
            }
        )

        response = self.client.post(
            reverse("atividade_inscricao", args=[self.atividade.pk]), data
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Envie pelo menos uma foto de evidência em formato JPG ou PNG.",
        )
        self.assertFalse(Trabalho.objects.exists())

    def test_user_can_submit_pdf_and_coauthor(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            data = self.personal_data() | self.academic_work_data() | {
                "acao": "submeter",
                "trabalho-titulo": "Saberes e práticas na EJA",
                "trabalho-arquivo": SimpleUploadedFile(
                    "trabalho.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                ),
                "coautor-TOTAL_FORMS": "2",
                "coautor-INITIAL_FORMS": "0",
                "coautor-MIN_NUM_FORMS": "0",
                "coautor-MAX_NUM_FORMS": "1000",
                "coautor-0-usuario": str(self.user.pk),
                "coautor-0-papel": Coautor.Papel.AUTOR,
                "coautor-0-ordem": "1",
                "coautor-1-usuario": str(self.coauthor_user.pk),
                "coautor-1-papel": Coautor.Papel.COAUTOR,
                "coautor-1-ordem": "2",
            }
            response = self.client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), data)
            self.assertRedirects(response, reverse("dashboard"))
            trabalho = Trabalho.objects.get(inscricao__usuario=self.user, inscricao__atividade=self.atividade)
            self.assertEqual(trabalho.titulo, "Saberes e práticas na EJA")
            self.assertEqual(
                trabalho.modalidade_apresentacao,
                Trabalho.ModalidadeApresentacao.ONLINE,
            )
            self.assertEqual(
                trabalho.eixo_proposta.nome,
                "Eixo 1: Planejamento com o Projeto Didático",
            )
            self.assertEqual(trabalho.versao_termos, Trabalho.VERSAO_ATUAL_TERMOS)
            self.assertIsNotNone(trabalho.termos_aceitos_em)
            self.assertTrue(trabalho.aceitou_termo_relato)
            self.assertTrue(trabalho.aceitou_termo_cessao)
            self.assertTrue(trabalho.aceitou_originalidade)
            self.assertEqual(trabalho.evidencias.count(), 1)
            self.assertTrue(
                Coautor.objects.filter(
                    trabalho=trabalho,
                    usuario=self.user,
                    papel=Coautor.Papel.AUTOR,
                    ordem=1,
                ).exists()
            )
            self.assertTrue(
                Coautor.objects.filter(
                    trabalho=trabalho,
                    nome="Pessoa Coautora",
                    papel=Coautor.Papel.COAUTOR,
                    ordem=2,
                ).exists()
            )
            download = self.client.get(reverse("trabalho_download", args=[trabalho.pk]))
            self.assertEqual(download.status_code, 200)
            for closer in download._resource_closers:
                closer()
            download._resource_closers.clear()

    def test_work_rejects_coauthor_not_registered_on_platform(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            data = self.personal_data() | self.academic_work_data() | {
                "acao": "submeter",
                "trabalho-titulo": "Trabalho com coautor não cadastrado",
                "trabalho-arquivo": SimpleUploadedFile(
                    "trabalho.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                ),
                "coautor-TOTAL_FORMS": "1",
                "coautor-INITIAL_FORMS": "0",
                "coautor-MIN_NUM_FORMS": "0",
                "coautor-MAX_NUM_FORMS": "1000",
                "coautor-0-nome": "Pessoa sem cadastro",
                "coautor-0-email": "nao-cadastrada@example.com",
                "coautor-0-papel": Coautor.Papel.AUTOR,
                "coautor-0-ordem": "1",
            }
            response = self.client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), data)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Este campo é obrigatório")
            self.assertFalse(Trabalho.objects.exists())

    def test_user_can_submit_detailed_experience_report(self):
        self.atividade.modelo_submissao = Atividade.ModeloSubmissao.RELATO_EXPERIENCIA
        self.atividade.save(update_fields=("modelo_submissao",))
        estado = Estado.objects.get(sigla="AL")
        cidade = Cidade.objects.filter(estado=estado).first()
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            data = self.personal_data() | {
                "acao": "submeter",
                "trabalho-titulo": "Formação territorial na EJA",
                "trabalho-apresentacao": "Justificativa e apresentação da experiência.",
                "trabalho-periodo_inicio": "2026-03-01",
                "trabalho-periodo_fim": "2026-03-10",
                "trabalho-turnos": "noite",
                "trabalho-duracao": "10 dias",
                "trabalho-carga_horaria": "20",
                "trabalho-estado": str(estado.pk),
                "trabalho-caracterizacao_publico": "35 estudantes do primeiro ciclo da EJA.",
                "trabalho-objetivo_geral": "Fortalecer a formação de educadores.",
                "trabalho-objetivos_especificos": "Compartilhar práticas e avaliar resultados.",
                "trabalho-desenvolvimento_metodologico": "Encontros, rodas de diálogo e oficinas.",
                "trabalho-consideracoes": "A experiência ampliou a participação.",
                "trabalho-referencias": "FREIRE, Paulo. Pedagogia da autonomia.",
                "trabalho-autorizacao_imagens": "sem",
                "trabalho-aceitou_termo_relato": "on",
                "trabalho-aceitou_originalidade": "on",
                "trabalho-arquivo": SimpleUploadedFile(
                    "relato.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                ),
                "coautor-TOTAL_FORMS": "1",
                "coautor-INITIAL_FORMS": "0",
                "coautor-MIN_NUM_FORMS": "0",
                "coautor-MAX_NUM_FORMS": "1000",
                "coautor-0-usuario": str(self.user.pk),
                "coautor-0-papel": Coautor.Papel.AUTOR,
                "coautor-0-ordem": "1",
                "municipio-TOTAL_FORMS": "1",
                "municipio-INITIAL_FORMS": "0",
                "municipio-MIN_NUM_FORMS": "0",
                "municipio-MAX_NUM_FORMS": "1000",
                "municipio-0-cidade": str(cidade.pk),
                "municipio-0-participantes": "35",
                "evidencia-TOTAL_FORMS": "2",
                "evidencia-INITIAL_FORMS": "0",
                "evidencia-MIN_NUM_FORMS": "0",
                "evidencia-MAX_NUM_FORMS": "2",
                "evidencia-0-arquivo": SimpleUploadedFile(
                    "evidencia-relato.jpg",
                    b"\xff\xd8\xffconteudo",
                    content_type="image/jpeg",
                ),
            }
            response = self.client.post(
                reverse("atividade_inscricao", args=[self.atividade.pk]), data
            )
            self.assertRedirects(response, reverse("dashboard"))
            trabalho = Trabalho.objects.get(inscricao__usuario=self.user)
            self.assertEqual(trabalho.n_participantes, 35)
            self.assertEqual(trabalho.turnos, ["noite"])
            self.assertTrue(trabalho.aceitou_termo_imagem)
            self.assertTrue(trabalho.aceitou_termo_cessao)
            self.assertEqual(trabalho.evidencias.count(), 1)
            self.assertTrue(
                TrabalhoMunicipio.objects.filter(
                    trabalho=trabalho, cidade=cidade, participantes=35
                ).exists()
            )

    def test_other_user_cannot_download_work(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            inscricao = Inscricao.objects.create(atividade=self.atividade, usuario=self.user)
            trabalho = Trabalho.objects.create(
                inscricao=inscricao,
                titulo="Trabalho protegido",
                arquivo=SimpleUploadedFile("protegido.pdf", b"%PDF", content_type="application/pdf"),
            )
            other = get_user_model().objects.create_user(username="outro@example.com", password="SenhaForte2026!")
            self.client.force_login(other)
            self.assertEqual(self.client.get(reverse("trabalho_download", args=[trabalho.pk])).status_code, 404)


class AtividadeManagementTests(TestCase):
    def create_activity(self, modalidade=Atividade.ModalidadeParticipacao.AMBAS):
        inicio = timezone.now() + timedelta(days=30)
        return Atividade.objects.create(
            tipo_id=Atividade.Tipo.EVENTO,
            modalidade=modalidade,
            vagas=100,
            vagas_online=100,
            titulo="Encontro de formação",
            descricao="Atividade para formação de educadores.",
            local="Centro de formação",
            data_inicio=inicio,
            data_fim=inicio + timedelta(days=1),
            inscricoes_fim=inicio - timedelta(days=1),
        )

    def test_management_requires_permission(self):
        regular = get_user_model().objects.create_user(username="regular@example.com", password="SenhaForte2026!")
        self.client.force_login(regular)
        self.assertEqual(self.client.get(reverse("atividade_list")).status_code, 403)

    def test_administracao_edita_inscricao_apos_encerramento(self):
        atividade = self.create_activity()
        atividade.inscricoes_fim = timezone.now() - timedelta(days=1)
        atividade.save(update_fields=("inscricoes_fim",))
        usuario = get_user_model().objects.create_user(username="participante")
        inscricao = Inscricao.objects.create(atividade=atividade, usuario=usuario)
        lista = reverse("atividade_inscricoes", args=[atividade.pk])
        edicao = reverse("atividade_inscricao_editar", args=[atividade.pk, inscricao.pk])

        self.client.force_login(usuario)
        self.assertEqual(self.client.get(edicao).status_code, 403)
        self.assertEqual(
            self.client.post(edicao, {"modalidade_inscricao": "online"}).status_code, 403
        )

        admin = get_user_model().objects.create_superuser(username="admin")
        self.client.force_login(admin)
        self.assertContains(self.client.get(lista), edicao)
        resposta = self.client.get(edicao)
        self.assertContains(resposta, usuario.username)
        self.assertEqual(resposta.context["form"]["modalidade_inscricao"].value(), "presencial")
        outra_atividade = self.create_activity()
        outra_edicao = reverse("atividade_inscricao_editar", args=[outra_atividade.pk, inscricao.pk])
        self.assertEqual(self.client.get(outra_edicao).status_code, 404)

        resposta = self.client.post(edicao, {"modalidade_inscricao": "online"})
        self.assertRedirects(resposta, lista)
        inscricao.refresh_from_db()
        self.assertEqual(inscricao.modalidade, Inscricao.Modalidade.ONLINE)
        self.assertIsNotNone(inscricao.alterado_em)

    def test_edicao_da_inscricao_atualiza_dados_pessoais_com_permissao(self):
        atividade = self.create_activity()
        usuario = get_user_model().objects.create_user(
            username="participante", first_name="Ana", last_name="Silva", email="ana@example.com"
        )
        educador = usuario.educador
        educador.telefone = "83999990000"
        educador.save(update_fields=("telefone",))
        inscricao = Inscricao.objects.create(atividade=atividade, usuario=usuario)
        edicao = reverse("atividade_inscricao_editar", args=[atividade.pk, inscricao.pk])
        dados = {
            "modalidade_inscricao": "online",
            "usuario-full_name": "Ana Souza",
            "usuario-email": "ana.souza@example.com",
            "educador-telefone": "83999991111",
        }

        operador = get_user_model().objects.create_user(username="operador")
        operador.user_permissions.add(
            Permission.objects.get(content_type__app_label="core", codename="change_inscricao")
        )
        self.client.force_login(operador)
        self.assertNotContains(self.client.get(edicao), 'name="educador-telefone"')
        self.assertEqual(self.client.post(edicao, dados).status_code, 302)
        educador.refresh_from_db()
        usuario.refresh_from_db()
        self.assertEqual(educador.telefone, "83999990000")
        self.assertEqual(usuario.get_full_name(), "Ana Silva")

        operador.user_permissions.add(
            Permission.objects.get(content_type__app_label="core", codename="change_educador")
        )
        resposta = self.client.get(edicao)
        self.assertEqual(resposta.context["user_form"]["full_name"].value(), "Ana Silva")
        self.assertEqual(resposta.context["educador_form"]["telefone"].value(), "83999990000")
        resposta = self.client.post(edicao, dados | {"educador-cpf": "123"})
        self.assertTrue(resposta.context["educador_form"].errors["cpf"])
        usuario.refresh_from_db()
        self.assertEqual(usuario.email, "ana@example.com")

        self.assertEqual(self.client.post(edicao, dados).status_code, 302)
        educador.refresh_from_db()
        usuario.refresh_from_db()
        self.assertEqual(educador.nome_completo, "Ana Souza")
        self.assertEqual(educador.telefone, "83999991111")
        self.assertEqual(usuario.email, "ana.souza@example.com")

    def test_edicao_da_inscricao_salva_endereco_e_formacao_nas_abas_do_perfil(self):
        atividade = self.create_activity()
        usuario = get_user_model().objects.create_user(username="participante", first_name="Ana")
        inscricao = Inscricao.objects.create(atividade=atividade, usuario=usuario)
        admin = get_user_model().objects.create_superuser(username="admin")
        self.client.force_login(admin)
        edicao = reverse("atividade_inscricao_editar", args=[atividade.pk, inscricao.pk])
        estado, _ = Estado.objects.get_or_create(sigla="PB", defaults={"nome_estado": "Paraíba"})
        cidade, _ = Cidade.objects.get_or_create(estado=estado, nome_cidade="João Pessoa")
        nivel, _ = Nivel.objects.get_or_create(codigo="mestrado", defaults={"nome": "Mestrado"})
        situacao, _ = Situacao.objects.get_or_create(codigo="cursando", defaults={"nome": "Cursando"})
        modalidade, _ = Modalidade.objects.get_or_create(codigo="presencial", defaults={"nome": "Presencial"})

        resposta = self.client.get(edicao)
        for aba in ("personal", "education", "address", "contact"):
            self.assertContains(resposta, f'id="{aba}-tab"')
        self.assertContains(resposta, f'href="{edicao}?adicionar_formacao=1#education-pane"')
        self.assertContains(
            self.client.get(edicao, {"adicionar_formacao": "1"}),
            'class="tab-pane active" id="education-pane"',
        )

        dados = {
            "modalidade_inscricao": "presencial",
            "usuario-full_name": "Ana",
            "endereco-logradouro": "Rua do Sol",
            "endereco-estado": estado.pk,
            "endereco-cidade": cidade.pk,
            "formacao-TOTAL_FORMS": 1,
            "formacao-INITIAL_FORMS": 0,
            "formacao-0-nivel": nivel.pk,
            "formacao-0-nome_curso": "Educação",
            "formacao-0-instituicao": "UFPB",
            "formacao-0-situacao": situacao.pk,
            "formacao-0-modalidade": modalidade.pk,
            "formacao-0-ano_inicio": 2020,
        }
        self.assertEqual(self.client.post(edicao, dados).status_code, 302)
        endereco = Endereco.objects.get(educador=usuario.educador)
        formacao = usuario.educador.formacoes.get()
        self.assertEqual(endereco.cidade, cidade)
        self.assertEqual(endereco.logradouro, "Rua do Sol")
        self.assertEqual(formacao.nome_curso, "Educação")

        dados.update({
            "formacao-INITIAL_FORMS": 1,
            "formacao-0-id": formacao.pk,
            "formacao-0-DELETE": "on",
        })
        self.assertEqual(self.client.post(edicao, dados).status_code, 302)
        self.assertFalse(usuario.educador.formacoes.exists())

    def test_superuser_can_open_management(self):
        admin = get_user_model().objects.create_superuser(
            username="admin.atividades@example.com", email="admin.atividades@example.com", password="SenhaForte2026!"
        )
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("atividade_list")).status_code, 200)
        response = self.client.get(reverse("atividade_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="endereco"')
        self.assertContains(response, "Informe o nome do local ou o endereço como texto.")
        self.assertContains(response, "Cole o link do local do evento no Google Maps.")
        self.assertContains(response, "Link do evento on-line")
        self.assertContains(response, "Use este campo para informar o acesso ao evento on-line.")
        self.assertContains(response, "Refeições disponíveis")
        self.assertContains(response, "Adicionar refeição")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_superuser_can_create_activity_with_meals_and_schedule_attachment(self):
        admin = get_user_model().objects.create_superuser(
            username="admin.refeicoes@example.com",
            email="admin.refeicoes@example.com",
            password="SenhaForte2026!",
        )
        self.client.force_login(admin)
        inicio = timezone.localtime(timezone.now() + timedelta(days=30)).replace(
            hour=8, minute=0, second=0, microsecond=0
        )
        fim = inicio + timedelta(days=1, hours=10)

        response = self.client.post(
            reverse("atividade_create"),
            {
                "tipo": Atividade.Tipo.EVENTO,
                "modalidade": Atividade.ModalidadeParticipacao.PRESENCIAL,
                "titulo": "Encontro com refeições",
                "senha_padrao_evento": "Encontro#Educadores2027",
                "descricao": "Atividade de dois dias.",
                "arquivo_programacao": SimpleUploadedFile("programacao.txt", b"08:00 Abertura"),
                "local": "Centro de convenções",
                "link": "https://example.com/encontro-refeicoes",
                "data_inicio": inicio.strftime("%Y-%m-%dT%H:%M"),
                "data_fim": fim.strftime("%Y-%m-%dT%H:%M"),
                "inscricoes_inicio": "",
                "inscricoes_fim": (inicio - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                "vagas": "100",
                "vagas_online": "0",
                "modelo_submissao": Atividade.ModeloSubmissao.ACADEMICO,
                "submissoes_fim": "",
                "ativo": "on",
                "refeicoes-TOTAL_FORMS": "2",
                "refeicoes-INITIAL_FORMS": "0",
                "refeicoes-MIN_NUM_FORMS": "0",
                "refeicoes-MAX_NUM_FORMS": "1000",
                "refeicoes-0-tipo": Refeicao.Tipo.CAFE_DA_MANHA,
                "refeicoes-0-data": inicio.strftime("%Y-%m-%d"),
                "refeicoes-0-horario": "08:00",
                "refeicoes-1-tipo": Refeicao.Tipo.ALMOCO,
                "refeicoes-1-data": inicio.strftime("%Y-%m-%d"),
                "refeicoes-1-horario": "12:00",
            },
        )

        self.assertRedirects(response, reverse("atividade_list"))
        atividade = Atividade.objects.get(titulo="Encontro com refeições")
        self.assertTrue(check_password("Encontro#Educadores2027", atividade.senha_padrao_evento))
        self.assertEqual(atividade.senha_padrao_evento_visivel, "Encontro#Educadores2027")
        self.assertNotIn("Encontro#Educadores2027", atividade.senha_padrao_evento_criptografada)
        edit = self.client.get(reverse("atividade_update", args=[atividade.pk]))
        self.assertContains(edit, 'name="senha_padrao_evento"')
        self.assertNotContains(edit, atividade.senha_padrao_evento)
        self.assertEqual(atividade.link, "https://example.com/encontro-refeicoes")
        self.assertEqual(atividade.refeicoes.count(), 2)
        self.assertTrue(
            atividade.refeicoes.filter(tipo=Refeicao.Tipo.CAFE_DA_MANHA).exists()
        )

        participante = get_user_model().objects.create_user(username="participante@example.com")
        self.client.force_login(participante)
        download_url = reverse("atividade_programacao_download", args=[atividade.pk])
        painel = self.client.get(reverse("dashboard"))
        self.assertContains(painel, f'href="{download_url}"')
        self.assertContains(painel, "Baixar programação")
        download = self.client.get(download_url)
        self.addCleanup(download.close)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Content-Disposition"], 'attachment; filename="programacao.txt"')
        self.assertEqual(b"".join(download.streaming_content), b"08:00 Abertura")

        sem_anexo = self.create_activity()
        url_sem_anexo = reverse("atividade_programacao_download", args=[sem_anexo.pk])
        self.assertNotContains(self.client.get(reverse("dashboard")), url_sem_anexo)
        self.assertEqual(self.client.get(url_sem_anexo).status_code, 404)

    def test_superuser_can_add_room_programs_and_link_them_to_activity(self):
        admin = get_user_model().objects.create_superuser(
            username="admin.salas.atividade@example.com",
            email="admin.salas.atividade@example.com",
            password="SenhaForte2026!",
        )
        self.client.force_login(admin)
        atividade = self.create_activity()
        tematica = TematicaSala.objects.create(nome="Alfabetização na EJA")
        data_programacao = timezone.localdate(atividade.data_inicio)
        url = reverse("atividade_add_room", args=[atividade.pk])

        page = self.client.get(reverse("atividade_update", args=[atividade.pk]))
        response = self.client.post(
            url,
            {
                "nova_sala-nome": "Sala de práticas",
                "nova_programacoes-TOTAL_FORMS": "2",
                "nova_programacoes-INITIAL_FORMS": "0",
                "nova_programacoes-MIN_NUM_FORMS": "1",
                "nova_programacoes-MAX_NUM_FORMS": "1000",
                "nova_programacoes-0-data": data_programacao.isoformat(),
                "nova_programacoes-0-turno": ProgramacaoSala.Turno.MANHA,
                "nova_programacoes-0-modalidade": ProgramacaoSala.Modalidade.PRESENCIAL,
                "nova_programacoes-0-link": "",
                "nova_programacoes-0-tematica": str(tematica.pk),
                "nova_programacoes-0-descricao": "Roda de conversa.",
                "nova_programacoes-0-mediador": "Ana Silva",
                "nova_programacoes-0-quantidade_max_participantes": "30",
                "nova_programacoes-1-data": data_programacao.isoformat(),
                "nova_programacoes-1-turno": ProgramacaoSala.Turno.TARDE,
                "nova_programacoes-1-modalidade": ProgramacaoSala.Modalidade.ONLINE,
                "nova_programacoes-1-link": "https://example.com/sala-praticas",
                "nova_programacoes-1-tematica": str(tematica.pk),
                "nova_programacoes-1-descricao": "Oficina on-line.",
                "nova_programacoes-1-quantidade_max_participantes": "50",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertContains(page, "Adicionar sala e programação")
        self.assertContains(page, 'id="activity-room-modal"')
        self.assertContains(page, "Salas e programações vinculadas")
        self.assertContains(page, "Nenhuma sala ou programação vinculada")
        self.assertNotContains(
            page,
            "Selecione as programações que os participantes poderão escolher na inscrição.",
        )
        self.assertEqual(response.status_code, 201)
        sala = Sala.objects.get(nome="Sala de práticas")
        self.assertEqual(sala.programacoes.count(), 2)
        self.assertEqual(sala.programacoes.get(turno="manha").mediador, "Ana Silva")
        self.assertQuerySetEqual(
            atividade.programacoes.order_by("pk"),
            sala.programacoes.order_by("pk"),
        )
        self.assertEqual(len(response.json()["programacoes"]), 2)
        self.assertEqual(response.json()["vagas"], 100)
        self.assertEqual(response.json()["vagas_online"], 100)
        self.assertContains(page, 'name="vagas"')
        self.assertContains(page, 'name="vagas_online"')

        updated_page = self.client.get(reverse("atividade_update", args=[atividade.pk]))
        self.assertContains(updated_page, "Sala de práticas")
        self.assertContains(updated_page, "Alfabetização na EJA")
        self.assertContains(updated_page, f'data-program-id="{sala.programacoes.first().pk}"')
        self.assertContains(updated_page, "2 programações")

        update_response = self.client.post(
            reverse("atividade_update", args=[atividade.pk]),
            {
                "tipo": atividade.tipo_id,
                "modalidade": atividade.modalidade,
                "titulo": atividade.titulo,
                "descricao": atividade.descricao,
                "local": atividade.local,
                "data_inicio": timezone.localtime(atividade.data_inicio).strftime("%Y-%m-%dT%H:%M"),
                "data_fim": timezone.localtime(atividade.data_fim).strftime("%Y-%m-%dT%H:%M"),
                "inscricoes_inicio": "",
                "inscricoes_fim": timezone.localtime(atividade.inscricoes_fim).strftime("%Y-%m-%dT%H:%M"),
                "vagas": "100",
                "vagas_online": "100",
                "modelo_submissao": atividade.modelo_submissao,
                "submissoes_fim": "",
                "ativo": "on",
            },
        )
        self.assertRedirects(update_response, reverse("atividade_list"))
        self.assertEqual(atividade.programacoes.count(), 2)

    def test_add_room_rejects_schedule_with_unavailable_modality(self):
        admin = get_user_model().objects.create_superuser(
            username="admin.modalidade.sala@example.com",
            email="admin.modalidade.sala@example.com",
            password="SenhaForte2026!",
        )
        self.client.force_login(admin)
        atividade = self.create_activity(Atividade.ModalidadeParticipacao.PRESENCIAL)
        tematica = TematicaSala.objects.create(nome="Tecnologias educacionais")

        response = self.client.post(
            reverse("atividade_add_room", args=[atividade.pk]),
            {
                "nova_sala-nome": "Sala incompatível",
                "nova_programacoes-TOTAL_FORMS": "1",
                "nova_programacoes-INITIAL_FORMS": "0",
                "nova_programacoes-MIN_NUM_FORMS": "1",
                "nova_programacoes-MAX_NUM_FORMS": "1000",
                "nova_programacoes-0-data": timezone.localdate(atividade.data_inicio).isoformat(),
                "nova_programacoes-0-turno": ProgramacaoSala.Turno.MANHA,
                "nova_programacoes-0-modalidade": ProgramacaoSala.Modalidade.ONLINE,
                "nova_programacoes-0-link": "https://example.com/incompativel",
                "nova_programacoes-0-tematica": str(tematica.pk),
                "nova_programacoes-0-descricao": "",
                "nova_programacoes-0-quantidade_max_participantes": "20",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("modalidade disponível", response.json()["errors"][0])
        self.assertFalse(Sala.objects.filter(nome="Sala incompatível").exists())

    def test_superuser_can_manage_schedules_from_linked_room_list(self):
        admin = get_user_model().objects.create_superuser(
            username="admin.programacoes.atividade@example.com",
            email="admin.programacoes.atividade@example.com",
            password="SenhaForte2026!",
        )
        self.client.force_login(admin)
        atividade = self.create_activity()
        sala = Sala.objects.create(nome="Sala de oficinas")
        tematica = TematicaSala.objects.create(nome="Práticas pedagógicas")
        data_programacao = timezone.localdate(atividade.data_inicio)
        programacao_existente = ProgramacaoSala.objects.create(
            sala=sala,
            data=data_programacao,
            turno=ProgramacaoSala.Turno.MANHA,
            modalidade=ProgramacaoSala.Modalidade.PRESENCIAL,
            tematica=tematica,
            quantidade_max_participantes=25,
        )
        outra_programacao = ProgramacaoSala.objects.create(
            sala=sala,
            data=data_programacao + timedelta(days=1),
            turno=ProgramacaoSala.Turno.MANHA,
            modalidade=ProgramacaoSala.Modalidade.PRESENCIAL,
            tematica=tematica,
            quantidade_max_participantes=25,
        )
        atividade.programacoes.add(programacao_existente, outra_programacao)
        payload = {
            "programacao-data": data_programacao.isoformat(),
            "programacao-turno": ProgramacaoSala.Turno.TARDE,
            "programacao-modalidade": ProgramacaoSala.Modalidade.ONLINE,
            "programacao-link": "https://example.com/oficina",
            "programacao-tematica": str(tematica.pk),
            "programacao-descricao": "Oficina inicial.",
            "programacao-mediador": "João Silva",
            "programacao-quantidade_max_participantes": "40",
        }

        page = self.client.get(reverse("atividade_update", args=[atividade.pk]))
        add_response = self.client.post(
            reverse("atividade_add_room_schedule", args=[atividade.pk, sala.pk]),
            payload,
        )

        self.assertContains(page, "Adicionar programação")
        self.assertContains(page, "Editar")
        self.assertContains(page, "Excluir")
        self.assertEqual(add_response.status_code, 201)
        self.assertEqual(add_response.json()["vagas"], 100)
        self.assertEqual(add_response.json()["vagas_online"], 100)
        nova_programacao = ProgramacaoSala.objects.get(
            pk=add_response.json()["programacao"]["id"]
        )
        self.assertTrue(atividade.programacoes.filter(pk=nova_programacao.pk).exists())
        self.assertEqual(nova_programacao.mediador, "João Silva")
        self.assertEqual(add_response.json()["programacao"]["mediador"], "João Silva")

        duplicate_response = self.client.post(
            reverse("atividade_add_room_schedule", args=[atividade.pk, sala.pk]),
            payload,
        )
        self.assertEqual(duplicate_response.status_code, 201)
        self.assertNotEqual(
            duplicate_response.json()["programacao"]["id"], nova_programacao.pk
        )
        self.assertEqual(
            atividade.programacoes.filter(
                sala=sala,
                data=data_programacao,
                turno=ProgramacaoSala.Turno.TARDE,
                modalidade=ProgramacaoSala.Modalidade.ONLINE,
            ).count(),
            2,
        )

        edit_response = self.client.post(
            reverse(
                "atividade_edit_room_schedule",
                args=[atividade.pk, nova_programacao.pk],
            ),
            payload
            | {
                "programacao-data": data_programacao,
                "programacao-hora_inicio": "21:30",
                "programacao-hora_fim": "22:30",
                "programacao-turno": ProgramacaoSala.Turno.NOITE,
                "programacao-descricao": "Oficina atualizada.",
                "programacao-mediador": "Maria Santos",
                "programacao-quantidade_max_participantes": "55",
            },
        )
        self.assertEqual(edit_response.status_code, 200)
        self.assertEqual(edit_response.json()["vagas_online"], 100)
        nova_programacao.refresh_from_db()
        self.assertEqual(
            edit_response.json()["programacao"]["data_iso"], data_programacao.isoformat()
        )
        self.assertEqual(nova_programacao.data, data_programacao)
        self.assertEqual(nova_programacao.hora_inicio.strftime("%H:%M"), "21:30")
        self.assertEqual(nova_programacao.hora_fim.strftime("%H:%M"), "22:30")
        self.assertEqual(nova_programacao.turno, ProgramacaoSala.Turno.NOITE)
        self.assertEqual(nova_programacao.mediador, "Maria Santos")
        self.assertEqual(nova_programacao.quantidade_max_participantes, 55)

        delete_response = self.client.post(
            reverse(
                "atividade_delete_room_schedule",
                args=[atividade.pk, nova_programacao.pk],
            )
        )
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(delete_response.json()["vagas"], 100)
        self.assertEqual(delete_response.json()["vagas_online"], 100)
        self.assertFalse(delete_response.json()["room_empty"])
        self.assertFalse(ProgramacaoSala.objects.filter(pk=nova_programacao.pk).exists())
        self.assertTrue(
            atividade.programacoes.filter(pk=programacao_existente.pk).exists()
        )


class InscricaoCapacidadeSalaTests(TestCase):
    personal_data = AtividadeFlowTests.personal_data
    create_programacao = AtividadeFlowTests.create_programacao

    def setUp(self):
        AtividadeFlowTests.setUp(self)
        self.manha = self.create_programacao("presencial", "Sala com uma vaga")
        self.manha.quantidade_max_participantes = 1
        self.manha.save(update_fields=("quantidade_max_participantes",))
        self.tarde = self.create_programacao(
            "presencial", "Sala da tarde", turno=ProgramacaoSala.Turno.TARDE
        )
        self.atividade.programacoes.add(self.manha, self.tarde)
        self.url = reverse("atividade_inscricao", args=[self.atividade.pk])

    def ocupar_sala(self, atividade=None, usuario=None):
        inscricao = Inscricao.objects.create(
            atividade=atividade or self.atividade,
            usuario=usuario or self.coauthor_user,
            modalidade="presencial",
        )
        inscricao.programacoes.add(self.manha, self.tarde)
        return inscricao

    def enviar_inscricao(self, acao="inscrever", manha=None):
        return self.client.post(
            self.url,
            self.personal_data()
            | {
                "acao": acao,
                "dados-programacoes": [str((manha or self.manha).pk), str(self.tarde.pk)],
            },
        )

    def test_full_room_disabled_and_direct_post_rejected(self):
        self.ocupar_sala()
        page = self.client.get(self.url)
        widget = page.context["dados_form"]["programacoes"]
        option = next(
            option
            for _group, options, _index in widget.field.widget.optgroups(
                widget.html_name, [], {}
            )
            for option in options
            if str(option["value"]) == str(self.manha.pk)
        )
        self.assertTrue(option["attrs"]["disabled"])
        self.assertEqual(option["attrs"]["data-lotada"], "true")
        self.assertContains(page, "Sem vagas")
        response = self.enviar_inscricao()
        self.assertEqual(response.status_code, 200)
        self.assertIn("sem vagas", response.context["dados_form"].errors["programacoes"][0])
        self.assertFalse(Inscricao.objects.filter(usuario=self.user).exists())
        self.assertEqual(self.manha.inscricoes.count(), 1)

    def test_last_available_place_accepted_then_room_becomes_full(self):
        response = self.enviar_inscricao()
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(self.manha.inscricoes.count(), 1)
        self.client.force_login(self.coauthor_user)
        response = self.enviar_inscricao()
        self.assertEqual(response.status_code, 200)
        self.assertIn("sem vagas", response.context["dados_form"].errors["programacoes"][0])
        self.assertEqual(self.manha.inscricoes.count(), 1)

    def verificar_programacao_independente(self, *, data=None, turno="manha", modalidade="presencial"):
        self.ocupar_sala()
        self.atividade.modalidade = Atividade.ModalidadeParticipacao.AMBAS
        self.atividade.save(update_fields=("modalidade",))
        programacao = ProgramacaoSala.objects.create(
            sala=self.manha.sala,
            data=data or self.manha.data,
            turno=turno,
            modalidade=modalidade,
            tematica=self.manha.tematica,
            quantidade_max_participantes=1,
        )
        complemento = self.create_programacao(
            modalidade,
            "Sala complementar",
            turno="tarde" if turno == "manha" else "manha",
            data=programacao.data,
        )
        self.atividade.programacoes.add(programacao, complemento)
        page = self.client.get(self.url)
        widget = page.context["dados_form"]["programacoes"]
        options = {
            str(option["value"]): option
            for _group, group_options, _index in widget.field.widget.optgroups(
                widget.html_name, [], {}
            )
            for option in group_options
        }
        self.assertEqual(options[str(self.manha.pk)]["attrs"]["data-lotada"], "true")
        self.assertEqual(options[str(programacao.pk)]["attrs"]["data-lotada"], "false")
        self.assertFalse(options[str(programacao.pk)]["attrs"].get("disabled", False))
        response = self.client.post(
            self.url,
            self.personal_data()
            | {
                "acao": "inscrever",
                "dados-modalidade_inscricao": modalidade,
                "dados-programacoes": [str(programacao.pk), str(complemento.pk)],
            },
        )
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(self.manha.inscricoes.count(), 1)
        self.assertEqual(programacao.inscricoes.count(), 1)
        self.assertTrue(programacao.inscricoes.filter(usuario=self.user).exists())

    def test_full_program_does_not_block_same_room_on_another_date(self):
        self.verificar_programacao_independente(data=self.manha.data + timedelta(days=1))

    def test_full_program_does_not_block_same_room_in_another_shift(self):
        self.verificar_programacao_independente(turno="tarde")

    def test_full_program_does_not_block_same_room_in_another_modality(self):
        self.verificar_programacao_independente(modalidade="online")

    def test_existing_participant_can_keep_full_room(self):
        inscricao = self.ocupar_sala(usuario=self.user)
        page = self.client.get(self.url)
        self.assertNotContains(page, 'data-lotada="true"')
        response = self.enviar_inscricao(acao="atualizar")
        self.assertRedirects(response, reverse("dashboard"))
        self.assertTrue(inscricao.programacoes.filter(pk=self.manha.pk).exists())
        self.assertEqual(self.manha.inscricoes.count(), 1)

    def test_switch_to_full_room_rejected_preserves_original_selection(self):
        self.ocupar_sala()
        alternativa = self.create_programacao("presencial", "Sala alternativa")
        self.atividade.programacoes.add(alternativa)
        inscricao = Inscricao.objects.create(atividade=self.atividade, usuario=self.user)
        inscricao.programacoes.add(alternativa, self.tarde)
        response = self.enviar_inscricao(acao="atualizar")
        self.assertEqual(response.status_code, 200)
        self.assertIn("sem vagas", response.context["dados_form"].errors["programacoes"][0])
        self.assertTrue(inscricao.programacoes.filter(pk=alternativa.pk).exists())
        self.assertFalse(inscricao.programacoes.filter(pk=self.manha.pk).exists())

    def test_shared_program_counts_participants_from_other_events(self):
        outra = Atividade.objects.get(pk=self.atividade.pk)
        outra.pk = None
        outra.titulo = "Outro evento"
        outra.save()
        outra.programacoes.add(self.manha, self.tarde)
        self.ocupar_sala(atividade=outra)
        response = self.enviar_inscricao()
        self.assertEqual(response.status_code, 200)
        self.assertIn("sem vagas", response.context["dados_form"].errors["programacoes"][0])
        self.assertFalse(Inscricao.objects.filter(atividade=self.atividade).exists())

    def test_cancellation_releases_room_place(self):
        self.ocupar_sala()
        self.client.force_login(self.coauthor_user)
        response = self.client.post(
            reverse("atividade_inscricao_cancelar", args=[self.atividade.pk])
        )
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(self.manha.inscricoes.count(), 0)
        self.client.force_login(self.user)
        self.assertRedirects(self.enviar_inscricao(), reverse("dashboard"))
        self.assertEqual(self.manha.inscricoes.count(), 1)


class InscricaoCapacidadeConcorrenteTests(TransactionTestCase):
    serialized_rollback = True
    personal_data = AtividadeFlowTests.personal_data
    create_programacao = AtividadeFlowTests.create_programacao
    setUp = InscricaoCapacidadeSalaTests.setUp

    @skipUnlessDBFeature("has_select_for_update")
    def test_shared_room_last_place_protected_between_simultaneous_events(self):
        from core.views.atividade import _carregar_atividade

        outra = Atividade.objects.get(pk=self.atividade.pk)
        outra.pk = None
        outra.titulo = "Evento concorrente"
        outra.save()
        outra.programacoes.add(self.manha, self.tarde)
        barreira = Barrier(2)

        def carregar_em_paralelo(*args, **kwargs):
            atividade = _carregar_atividade(*args, **kwargs)
            barreira.wait(timeout=10)
            return atividade

        def inscrever(usuario, atividade_id, cpf):
            close_old_connections()
            try:
                client = Client()
                client.force_login(usuario)
                dados = self.personal_data() | {
                    "acao": "inscrever",
                    "usuario-email": usuario.email,
                    "dados-cpf": cpf,
                    "dados-programacoes": [str(self.manha.pk), str(self.tarde.pk)],
                }
                return client.post(
                    reverse("atividade_inscricao", args=[atividade_id]), dados
                )
            finally:
                close_old_connections()

        with patch("core.views.atividade._carregar_atividade", side_effect=carregar_em_paralelo):
            with ThreadPoolExecutor(max_workers=2) as executor:
                primeira = executor.submit(inscrever, self.user, self.atividade.pk, "52998224725")
                segunda = executor.submit(inscrever, self.coauthor_user, outra.pk, "11144477735")
                respostas = [primeira.result(timeout=30), segunda.result(timeout=30)]
        self.assertEqual(sorted(response.status_code for response in respostas), [200, 302])
        rejeitada = next(response for response in respostas if response.status_code == 200)
        self.assertContains(rejeitada, "está sem vagas. Escolha outra sala.")
        self.assertEqual(self.manha.inscricoes.count(), 1)
        self.assertEqual(Inscricao.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_event_last_place_protected_with_available_rooms(self):
        self.atividade.vagas = 1
        self.atividade.save(update_fields=("vagas",))
        for programacao in (self.manha, self.tarde):
            programacao.quantidade_max_participantes = 50
            programacao.save(update_fields=("quantidade_max_participantes",))
        barreira = Barrier(2)

        def inscrever(usuario, cpf):
            close_old_connections()
            try:
                client = Client()
                client.force_login(usuario)
                dados = self.personal_data() | {
                    "acao": "inscrever", "usuario-email": usuario.email,
                    "dados-cpf": cpf,
                    "dados-programacoes": [str(self.manha.pk), str(self.tarde.pk)],
                }
                barreira.wait(timeout=10)
                return client.post(reverse("atividade_inscricao", args=[self.atividade.pk]), dados)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            primeira = executor.submit(inscrever, self.user, "52998224725")
            segunda = executor.submit(inscrever, self.coauthor_user, "11144477735")
            respostas = [primeira.result(timeout=30), segunda.result(timeout=30)]
        self.assertEqual(sorted(response.status_code for response in respostas), [200, 302])
        self.assertEqual(self.atividade.inscricoes.count(), 1)
        self.assertGreater(self.manha.vagas_disponiveis, 0)
        rejeitada = next(response for response in respostas if response.status_code == 200)
        self.assertContains(rejeitada, "A quantidade de vagas para esta modalidade foi atingida.")
