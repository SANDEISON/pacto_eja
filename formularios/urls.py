from django.urls import path
from . import views
urlpatterns = [
    path("<int:pk>/excluir/", views.excluir, name="formularios_excluir"),
    path("imagens/enviar/", views.enviar_imagem, name="formularios_enviar_imagem"),
    path("imagens/<int:pk>/", views.imagem, name="formularios_imagem"),
    path("versoes/<int:pk>/visualizar/", views.visualizar, name="formularios_visualizar"),
    path("", views.lista, name="formularios_lista"),
    path("novo/", views.editor, name="formularios_criar"),
    path("<int:pk>/editar/", views.editor, name="formularios_editar"),
    path("<int:pk>/respostas/", views.respostas, name="formularios_respostas"),
    path("arquivos/<int:pk>/", views.arquivo, name="formularios_arquivo"),
]
