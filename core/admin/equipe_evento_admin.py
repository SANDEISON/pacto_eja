from django.contrib import admin
from core.models import EquipeEvento, FuncaoEquipe


@admin.register(FuncaoEquipe)
class FuncaoEquipeAdmin(admin.ModelAdmin):
    list_display = ("nome", "ativo")
    search_fields = ("nome", "descricao")
    list_filter = ("ativo",)


@admin.register(EquipeEvento)
class EquipeEventoAdmin(admin.ModelAdmin):
    list_display = ("nome", "atividade", "funcao", "status", "instituicao")
    list_filter = ("atividade", "funcao", "status")
    search_fields = ("usuario__first_name", "usuario__last_name", "usuario__email", "usuario__educador__nome_completo", "atividade__titulo")
    autocomplete_fields = ("usuario", "atividade", "funcao")
    readonly_fields = ("criado_em", "atualizado_em")
    list_select_related = ("usuario__educador", "atividade", "funcao")
