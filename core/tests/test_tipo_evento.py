from datetime import timedelta

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.forms.atividade_form import AtividadeForm
from core.models import Atividade, TipoEvento


class TipoEventoTests(TestCase):
    def test_novo_tipo_disponivel_no_formulario(self):
        tipo = TipoEvento.objects.create(codigo="oficina", nome="Oficina")
        campo = AtividadeForm().fields["tipo"]
        self.assertEqual(campo.clean("oficina"), tipo)

    def test_tipo_associado_nao_pode_ser_excluido(self):
        tipo = TipoEvento.objects.create(codigo="oficina", nome="Oficina")
        agora = timezone.now()
        atividade = Atividade.objects.create(
            tipo=tipo, titulo="Oficina", descricao="Teste", local="Escola",
            data_inicio=agora, data_fim=agora + timedelta(days=1),
            inscricoes_fim=agora,
        )
        self.assertEqual(atividade.get_tipo_display(), "Oficina")
        with self.assertRaises(ProtectedError):
            tipo.delete()


class TipoEventoMigrationTests(TransactionTestCase):
    def test_preserva_tipos_das_atividades_existentes(self):
        anterior = [("core", "0070_alter_rascunhoinscricao_etapa")]
        atual = [("core", "0071_tipoevento_alter_atividade_tipo")]
        executor = MigrationExecutor(connection)
        executor.migrate(anterior)
        try:
            apps = executor.loader.project_state(anterior).apps
            AtividadeAntiga = apps.get_model("core", "Atividade")
            agora = timezone.now()
            ids = {}
            for codigo in ("evento", "palestra", "curso"):
                atividade = AtividadeAntiga.objects.create(
                    tipo=codigo, titulo=codigo, descricao="Teste",
                    data_inicio=agora, data_fim=agora, inscricoes_fim=agora,
                )
                ids[atividade.pk] = codigo
            executor = MigrationExecutor(connection)
            executor.migrate(atual)
            apps = executor.loader.project_state(atual).apps
            Tipo = apps.get_model("core", "TipoEvento")
            AtividadeNova = apps.get_model("core", "Atividade")
            self.assertEqual(set(Tipo.objects.values_list("codigo", "nome")), {
                ("evento", "Evento"), ("palestra", "Palestra"), ("curso", "Curso"),
            })
            for atividade in AtividadeNova.objects.filter(pk__in=ids).select_related("tipo"):
                self.assertEqual(atividade.tipo.codigo, ids[atividade.pk])
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
