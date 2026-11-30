"""Pedido de 30/11/2026: tabelas do orçamento sem rolagem para o lado (cada pesquisa na sua coluna), conferência rápida dos produtos e cargos
(as 3 pesquisas lado a lado, sem abrir item por item) e a foto do produto tirada do próprio comprovante."""
import json

import pymupdf
import pytest

from test_v07 import cliente, _novo   # noqa: F401
from test_diligencia_sejc import _projeto_com_itens


def _pdf_com_foto():
    """Página de loja: uma faixa larga no alto (banner), um logo pequeno e a foto do produto quadrada; e texto com o preço."""
    d = pymupdf.open()
    pg = d.new_page(width=842, height=595)
    for rect, cor in ((pymupdf.Rect(0, 0, 842, 80), (0.9, 0.1, 0.1)), (pymupdf.Rect(20, 100, 60, 140), (0.1, 0.1, 0.9)),
                      (pymupdf.Rect(100, 150, 400, 450), (0.2, 0.7, 0.2))):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, int(rect.width), int(rect.height)), False)
        pix.set_rect(pix.irect, tuple(int(c * 255) for c in cor))
        pg.insert_image(rect, pixmap=pix)
    pg.insert_text((450, 200), 'Leite UHT Italac Integral 1L  R$ 5,58', fontsize=12)
    return d.tobytes()


def test_foto_do_produto_e_pagina_tiradas_do_comprovante(cliente, tmp_path):
    from orcamento import db, imagens
    pid = _novo(cliente)
    sha, rel = db.guardar_arquivo(pid, 'loja.pdf', _pdf_com_foto())
    pg = pymupdf.open(stream=_pdf_com_foto())[0]
    r = imagens.retangulo_da_foto(pg)
    assert r is not None and (round(r.x0), round(r.y0), round(r.x1), round(r.y1)) == (100, 150, 400, 450)   # nem a faixa larga, nem o logo pequeno
    foto = cliente.get(f'/p/{pid}/imagem', params={'rel': rel, 'tipo': 'foto'})
    assert foto.status_code == 200 and foto.headers['content-type'] == 'image/png' and foto.content[:4] == b'\x89PNG'
    assert 'immutable' in foto.headers['cache-control']
    assert cliente.get(f'/p/{pid}/imagem', params={'rel': rel, 'tipo': 'foto'}).content == foto.content      # a segunda vez sai do disco
    mini = cliente.get(f'/p/{pid}/imagem', params={'rel': rel, 'tipo': 'mini'})
    assert mini.status_code == 200 and mini.headers['content-type'] == 'image/jpeg'
    assert cliente.get(f'/p/{pid}/imagem', params={'rel': rel, 'tipo': 'pagina', 'n': 2}).status_code == 404    # o PDF só tem 1 página
    # comprovante sem foto de produto (página de vaga, proposta digitada): vale a página pequena
    _, rel2 = db.guardar_arquivo(pid, 'vaga.pdf', _pagina_so_texto())
    assert cliente.get(f'/p/{pid}/imagem', params={'rel': rel2, 'tipo': 'foto'}).headers['content-type'] == 'image/jpeg'
    # só arquivos do próprio projeto
    outro = _novo(cliente)
    assert cliente.get(f'/p/{outro}/imagem', params={'rel': rel, 'tipo': 'foto'}).status_code == 404
    assert cliente.get(f'/p/{pid}/imagem', params={'rel': '../../orcamento.db', 'tipo': 'mini'}).status_code == 404


def _pagina_so_texto():
    d = pymupdf.open()
    d.new_page().insert_text((50, 80), 'Assistente Social - Salário R$ 3.000,00', fontsize=12)
    return d.tobytes()


def test_diferencas_entre_os_anuncios():
    from orcamento.conferencia import marcar_diferencas

    def marcadas(texto, outros):
        return [t for t, d in marcar_diferencas(texto, outros) if d]
    iguais = ['Pão de Forma Visconti Integral 400 g', 'Pão Forma Integral Visconti Pacote 400g']
    assert marcadas('Pão de Forma Integral Visconti 400g', iguais) == []                                 # '400 g' e '400g' são a mesma coisa
    assert marcadas('Pão Forma Integral Visconti Pacote 400g', iguais[:1] + ['Pão de Forma Integral Visconti 400g']) == ['Pacote']
    assert marcadas('Café Pilão Tradicional 250g', ['Café Pilão 500g', 'Café Pilão 500 g Almofada']) == ['Tradicional', '250g']
    assert marcadas('Assistente Administrativo', ['Auxiliar Administrativo']) == ['Assistente']           # vaga × título do cargo
    assert marcadas('Leite Integral', []) == [] and marcar_diferencas('', ['x']) == []


def test_conferir_as_pesquisas_lado_a_lado(cliente):
    from orcamento import db
    pid = _projeto_com_itens(cliente)
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'rh', 'nome': 'Assistente Social', 'horas_mes': '60', 'meses': '10'})
    pag = cliente.get(f'/p/{pid}/conferir').text
    assert pag.count('<article class="conf conf--falta"') == 3 and 'id="c-mat-1-0"' in pag and 'id="c-mat-1-1"' in pag and 'id="c-rh-2"' in pag
    assert 'Pedido: <b>Leite Italac 1L</b>' in pag and '0</b> de 3 conferidos' in pag and 'data-filtro="rh"' in pag and 'data-filtro="mat-1"' in pag
    assert pag.count('data-visor-grupo="c-mat-1-0"') == 3 and 'tipo=foto' in pag and 'id="visor"' in pag               # foto das 3 lojas, abrem no visor
    assert 'Página na loja' in pag and 'Comprovante' in pag and 'Sem pesquisa' in pag                                    # o cargo ainda não tem vagas
    # marcar como conferido (como a tela faz: sem recarregar, resposta em JSON) e desfazer
    import re
    ass = re.search(r'name="chave" value="mat:1:Leite Italac 1L"><input type="hidden" name="assinatura" value="([0-9a-f]+)"', pag).group(1)
    r = cliente.post(f'/p/{pid}/conferir', data={'chave': 'mat:1:Leite Italac 1L', 'assinatura': ass, 'acao': 'marcar'}, headers={'Accept': 'application/json'})
    assert r.json() == dict(ok=True, estado='conferido', conferidos=1, total=3)
    v = db.carregar(pid)[1]
    assert 'conf--conferido' in cliente.get(f'/p/{pid}/conferir').text and db.carregar(pid)[1] == v                     # não cria versão do projeto
    assert any(e['tipo'] == 'CONFERIDO' for e in db.historico(pid)[1])                                                 # mas fica no registro
    # a pesquisa mudou depois da conferência: o item volta a pedir conferência
    p = db.carregar(pid)[0]
    p.rubricas[0].subitens[0].precos[1] = 610
    db.salvar(pid, p, motivo='preço novo')
    pag = cliente.get(f'/p/{pid}/conferir').text
    assert 'conf--mudou' in pag and 'As pesquisas mudaram depois da conferência' in pag and '0</b> de 3 conferidos' in pag
    # tela desatualizada: não marca o que a pessoa não viu
    r = cliente.post(f'/p/{pid}/conferir', data={'chave': 'mat:1:Leite Italac 1L', 'assinatura': ass, 'acao': 'marcar'}, headers={'Accept': 'application/json'})
    assert r.status_code == 409 and 'mudaram' in r.json()['mensagem']
    # sem JavaScript: o formulário volta para o mesmo item
    r = cliente.post(f'/p/{pid}/conferir', data={'chave': 'rh:2', 'acao': 'marcar'}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'].endswith('#c-rh-2')
    r = cliente.post(f'/p/{pid}/conferir', data={'chave': 'rh:2', 'acao': 'desmarcar'}, headers={'Accept': 'application/json'})
    assert r.json()['estado'] == 'falta'


def test_tabelas_do_projeto_sem_rolagem_para_o_lado(cliente):
    pid = _projeto_com_itens(cliente)
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'rh', 'nome': 'Assistente Social', 'horas_mes': '60', 'meses': '10', 'quantidade': '3'})
    pag = cliente.get(f'/p/{pid}').text
    rh = pag[pag.index('id="mao-de-obra"'):pag.index('id="materiais"')]
    mat = pag[pag.index('id="materiais"'):pag.index('id="verificacao"')]
    for parte in (rh, mat):
        assert 'class="tabela-rolagem"' not in parte and 'role="table"' in parte                                   # linhas em grade, não tabela larga
    assert 'plano plano--cargos' in rh and rh.count('<span role="columnheader">Vaga ') == 3 and '3 profissionais' in rh
    assert f'href="/p/{pid}/rh/2"' in rh and f'href="/p/{pid}/conferir#c-rh-2"' in rh                                 # o nome abre o cargo; e a conferência
    assert 'plano plano--produtos' in mat and mat.count('class="plano__foto"') == 6 and 'Total de cada orçamento' in mat   # a foto de cada loja
    assert f'href="/p/{pid}/mat/1#sub1"' in mat and f'href="/p/{pid}/conferir#c-mat-1-0"' in mat
    assert f'href="/p/{pid}/conferir"' in pag and '0/3' in pag                                                         # no passo da pesquisa
    # na tela da rubrica: a foto na linha de cada item e no cartão de cada pesquisa
    pag = cliente.get(f'/p/{pid}/mat/1').text
    assert pag.count('class="item-resumo__foto"') == 2 and pag.count('class="pesquisa__foto"') == 6
