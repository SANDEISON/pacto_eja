from io import BytesIO

from django import forms
from django.http import FileResponse
from django.utils.text import slugify
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from core.models import Atividade, EquipeEvento, FuncaoEquipe
from .catalog_management import CatalogListView


class EquipeFiltroForm(forms.Form):
    atividade = forms.ModelChoiceField(label="Evento", queryset=Atividade.objects.order_by("titulo"), required=False, empty_label="Todos os eventos")
    funcao = forms.ModelChoiceField(label="Função", queryset=FuncaoEquipe.objects.all(), required=False, empty_label="Todas as funções")
    status = forms.ChoiceField(label="Status", choices=(("", "Todos os status"), *EquipeEvento.Status.choices), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select"


class EquipeListView(CatalogListView):
    catalog_key = "equipes-eventos"

    def get_queryset(self):
        queryset = super().get_queryset()
        self.filtros = EquipeFiltroForm(self.request.GET)
        if not self.filtros.is_valid():
            return queryset.none()
        for campo, valor in self.filtros.cleaned_data.items():
            if valor:
                queryset = queryset.filter(**{campo: valor})
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["equipe_filtros"] = self.filtros
        atividade = self.filtros.cleaned_data.get("atividade") if self.filtros.is_valid() else None
        context["atividade_filtro_id"] = atividade.pk if atividade else None
        return context


class EquipeExportView(EquipeListView):
    def has_permission(self):
        return super().has_permission() and self.request.user.has_perm("core.export_equipeevento")

    def get(self, request, *args, **kwargs):
        registros = self.get_queryset()
        self.object_list = registros
        if not self.filtros.is_valid():
            return self.render_to_response(self.get_context_data(object_list=registros), status=400)
        wb = Workbook()
        ws = wb.active
        ws.title = "Equipe"
        ws.append(["Evento", "Nome", "E-mail", "Telefone", "Instituição", "Função", "Status", "Observações"])
        for membro in registros.iterator():
            ws.append([membro.atividade.titulo, membro.nome, membro.usuario.email,
                membro.telefone_contato, membro.instituicao, membro.funcao.nome,
                membro.get_status_display(), membro.observacoes])
        for row in ws:
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1B4965")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col, width in {"A": 42, "B": 36, "C": 36, "D": 22, "E": 35, "F": 28, "G": 18, "H": 55}.items():
            ws.column_dimensions[col].width = width
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        atividade = self.filtros.cleaned_data.get("atividade")
        nome = slugify(atividade.titulo)[:80] if atividade else "todos-os-eventos"
        response = FileResponse(buffer, as_attachment=True, filename=f"Equipe-{nome}.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Cache-Control"] = "private, no-store"
        return response
