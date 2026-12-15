from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import Formulario, VersaoFormulario, RespostaFormulario, RespostaItem, ArquivoResposta


@admin.register(Formulario)
class FormularioAdmin(admin.ModelAdmin):
    list_display = ("titulo", "tipo", "criado_por", "criado_em", "abrir_construtor")
    list_filter = ("tipo",)
    search_fields = ("titulo", "descricao")
    readonly_fields = ("criado_em", "abrir_construtor")

    @admin.display(description="Construtor")
    def abrir_construtor(self, obj):
        if not obj or not obj.pk:
            return "Salve para abrir o construtor."
        return format_html('<a href="{}">Editar perguntas e publicar</a>', reverse("formularios_editar", args=[obj.pk]))

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "tipo") if obj and obj.versoes.filter(publicada=True).exists() else fields

    def get_changeform_initial_data(self, request):
        return {"criado_por": request.user.pk}


@admin.register(VersaoFormulario)
class VersaoFormularioAdmin(admin.ModelAdmin):
    list_display = ("formulario", "numero", "publicada", "criada_em")
    list_filter = ("publicada", "formulario__tipo")
    search_fields = ("formulario__titulo",)
    readonly_fields = ("criada_em",)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.publicada:
            return ("formulario", "numero", "publicada", "estrutura", "criada_em")
        return super().get_readonly_fields(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False


class ConsultaAdmin(admin.ModelAdmin):
    """Respostas são consultadas aqui e preenchidas pelos fluxos da atividade."""
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class RespostaItemInline(admin.TabularInline):
    model = RespostaItem
    fields = ("chave", "valor")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(RespostaFormulario)
class RespostaFormularioAdmin(ConsultaAdmin):
    list_display = ("id", "versao", "respondente", "enviada", "atualizada_em")
    list_filter = ("enviada", "versao__formulario__tipo")
    search_fields = ("versao__formulario__titulo", "respondente__username", "respondente__email")
    inlines = (RespostaItemInline,)


@admin.register(RespostaItem)
class RespostaItemAdmin(ConsultaAdmin):
    list_display = ("id", "resposta", "chave")
    search_fields = ("chave",)


@admin.register(ArquivoResposta)
class ArquivoRespostaAdmin(ConsultaAdmin):
    list_display = ("id", "item", "baixar")
    exclude = ("arquivo",)
    readonly_fields = ("baixar",)

    @admin.display(description="Arquivo")
    def baixar(self, obj):
        return format_html('<a href="{}">Baixar arquivo</a>', reverse("formularios_arquivo", args=[obj.pk]))
