"""Diligência da SEJC de 26/11/2026 (9ª análise do plano de um projeto real):

- Plano de Aplicação e Grade Comparativa: a descrição do item sem a marca do fabricante — "somente o produto, tipo, quantidade, valor unitário";
  "Exemplo: Sabão em Pó - 1,6kg" (regra R19);
- comprovantes: os PDFs que o sistema guardava tinham uma faixa amarela por cima do alto da página e só as primeiras páginas — "sobreposição de
  conteúdo, consistindo em recortes ou capturas de tela". Pelo Decreto Estadual nº 67.888/2023, a pesquisa vai em PDF com o site consultado,
  a data e o horário; prints, recortes e links não valem (R18). "Guardar de novo os comprovantes" refaz todos no formato do navegador;
- marketplace (Mercado Livre, Magazine Luiza, Amazon…): o comprovante mostra a loja que vende e entrega, e são o nome e o CNPJ dela que vão
  para a grade (R20)."""
import asyncio

import pymupdf

from test_v07 import cliente, _novo   # noqa: F401  (a fixture e o projeto de teste)

CNPJS = ('11.222.333/0001-81', '11.444.777/0001-61', '45.997.418/0001-53')


def _pdf(texto):
    """PDF com o texto dado (vazio = uma página sem texto, como uma captura de tela)."""
    d = pymupdf.open()
    pg = d.new_page()
    if texto:
        pg.insert_textbox(pymupdf.Rect(30, 30, 570, 800), texto, fontsize=9)
    return d.tobytes()


def _projeto_com_itens(cliente):
    from orcamento import db
    from orcamento.modelo import Evidencia, Fonte, Subitem
    pid = _novo(cliente)
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'material', 'nome': 'Alimentação', 'regra': 'mercado', 'meses': '10'})
    p = db.carregar(pid)[0]

    def fonte(k, nome, url, texto, origem='navegador'):
        sha, rel = db.guardar_arquivo(pid, f'comprovante_{k}.pdf', _pdf(texto))
        return Fonte(nome=nome, cnpj=CNPJS[k], data_pesquisa='2026-11-20', evidencia=Evidencia(arquivo=rel, sha256=sha, url=url, origem=origem))
    pagina = lambda preco: f'Leite UHT Integral 1L R$ {preco} em estoque. ' + 'Descrição do produto e informações nutricionais. ' * 8
    leite = Subitem(descricao='Leite', marca='Italac', especificacao='1L', qtd=20, precos=[558, 600, 650], valor_plano=558, confirmacao='descrição',
                    produtos=['Leite UHT Italac Integral 1L'] * 3, fontes=[
                        fonte(0, 'LOJA ALFA LTDA', 'https://www.loja-alfa.com.br/leite/p',
                              'PESQUISA DE PREÇO | Loja Alfa | Leite 1L | quantidade 20 × R$ 5,58 = R$ 111,60 | CEP 01001-000 | 2026-10-10T01:33:12-03:00\n' + pagina('5,58')),
                        fonte(1, 'MAGAZINE LUIZA S/A', 'https://www.magazineluiza.com.br/leite/p/abc',
                              '27/11/2026, 10:03 Leite Integral 1L\nVendido por Mercadinho Beta e entregue por Magalu\n' + pagina('6,00')),
                        fonte(2, 'LOJA GAMA LTDA', 'https://www.loja-gama.com.br/leite/p', '', origem='pdf')])
    sabao = Subitem(descricao='Sabão em Pó', especificacao='1,6kg', qtd=3, precos=[1899, 1999, 2099], valor_plano=1899, confirmacao='descrição',
                    produtos=['Sabão em Pó Omo Lavagem Perfeita 1,6kg'] * 3, fontes=[
                        fonte(0, 'AMERICANAS S.A.', 'https://www.americanas.com.br/sabao/p', 'Este produto é vendido e entregue por americanas\n' + pagina('18,99')),
                        fonte(1, 'MERCADO LIVRE LTDA', 'https://www.mercadolivre.com.br/sabao', 'Sabão em pó 1,6kg\n' + pagina('19,99')),
                        fonte(2, 'LOJA GAMA LTDA', 'https://www.loja-gama.com.br/sabao/p', '27/11/2026, 10:05 ' + pagina('20,99'))])
    p.rubricas[0].subitens = [leite, sabao]
    db.salvar(pid, p, autor='sistema (pesquisa automática)', motivo='pesquisa')
    return pid


def test_grade_e_plano_saem_sem_a_marca(cliente):
    from openpyxl import Workbook
    from orcamento import db, exportar, pacote
    from orcamento.modelo import Subitem, descricao_generica
    # os exemplos da própria diligência: a marca riscada sai, o resto fica
    for desc, marca, esp, produtos, esperado in (
            ('Leite', 'Italac', '1L', [], 'Leite 1L'), ('Café Solúvel 3 Corações', None, '100g', [], 'Café Solúvel 100g'),
            ('Pão de Forma Integral Visconti', None, '400g', [], 'Pão de Forma Integral 400g'), ('Maionese Hellmann\'s', None, '500g', [], 'Maionese 500g'),
            ('Manteiga com Sal', 'Président', '250g', [], 'Manteiga com Sal 250g'), ('Água de Coco', 'Kero Coco', '1L', [], 'Água de Coco 1L'),
            ('Sabão em Pó', None, '1,6kg', ['Sabão em Pó Omo Lavagem Perfeita 1,6kg'], 'Sabão em Pó 1,6kg'),
            ('Biscoito de Polvilho', None, '100g', ['Biscoito de Polvilho Salgado Cassini 100g'], 'Biscoito de Polvilho 100g')):
        assert descricao_generica(Subitem(descricao=desc, marca=marca, especificacao=esp, qtd=1, produtos=produtos or [None] * 3)) == esperado
    pid = _projeto_com_itens(cliente)
    p = db.carregar(pid)[0]
    wb = pacote.montar_planilha(p)
    textos = [str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value]
    assert not [t for t in textos if 'Italac' in t or 'Omo' in t]
    assert [t for t in textos if t.startswith('Leite 1L (20 unidades x R$')] and 'Leite 1L' in textos and 'Sabão em Pó 1,6kg' in textos
    wb2 = Workbook()
    exportar.grade(wb2, p); exportar.plano(wb2, p)
    assert not [str(c.value) for ws in wb2.worksheets for row in ws.iter_rows() for c in row if c.value and 'Italac' in str(c.value)]
    # dentro do sistema a marca continua: é ela que garante o mesmo produto nas 3 lojas
    assert p.rubricas[0].subitens[0].marca == 'Italac' and 'Italac' in cliente.get(f'/p/{pid}/mat/1').text


def test_comprovante_antigo_print_e_marketplace_na_verificacao(cliente):
    from orcamento import db
    from orcamento.calculo import verificar
    pid = _projeto_com_itens(cliente)
    al = [(a.regra, a.gravidade, a.mensagem) for a in verificar(db.carregar(pid)[0]) if a.regra in ('R18', 'R20')]
    assert ('R18', 'erro') in {(r, g) for r, g, m in al if 'pesquisa 1 (LOJA ALFA LTDA)' in m and 'formato que a SEJC recusou' in m}
    assert [m for r, g, m in al if r == 'R18' and g == 'atencao' and 'pesquisa 3 (LOJA GAMA LTDA)' in m and 'captura de tela' in m]   # PDF anexado sem texto
    # marketplace: o comprovante diz que quem vende é outra loja → a grade tem de ter o nome e o CNPJ dela
    assert [m for r, g, m in al if r == 'R20' and g == 'atencao' and '"Mercadinho Beta e entregue por Magalu"' not in m and 'Mercadinho Beta' in m
            and 'MAGAZINE LUIZA S/A' in m]
    assert [m for r, g, m in al if r == 'R20' and g == 'atencao' and 'MERCADO LIVRE LTDA' in m]               # não mostra quem vende
    assert not [m for r, g, m in al if 'AMERICANAS' in m]                                                       # "vendido e entregue por americanas"
    assert not [m for r, g, m in al if 'Sabão' in m and r == 'R18']                                           # comprovantes no formato novo


def test_guardar_de_novo_os_comprovantes_no_formato_do_navegador(cliente, monkeypatch):
    from orcamento import db, servico
    from orcamento.calculo import verificar
    from orcamento.modelo import Evidencia, PesquisaSalarial
    pid = _projeto_com_itens(cliente)
    # um cargo com uma vaga guardada no formato antigo
    p = db.carregar(pid)[0]
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'rh', 'nome': 'Psicólogo', 'horas_mes': '40', 'meses': '10'})
    p = db.carregar(pid)[0]
    sha, rel = db.guardar_arquivo(pid, 'vaga.pdf', _pdf('PESQUISA SALARIAL | Psicólogo | Empresa Delta | capturado em 2026-10-09 | https://vagas.exemplo/1\n'
                                                      'Psicólogo Salário R$ 3.000,00 ' + 'Descrição da vaga. ' * 30))
    p.rubricas[1].pesquisas = [PesquisaSalarial(nome='EMPRESA DELTA', cnpj=CNPJS[0], valor=300000, faixa_min=300000, data_pesquisa='2026-10-09',
                                                evidencia=Evidencia(arquivo=rel, sha256=sha, url='https://vagas.exemplo/1', origem='navegador'))]
    db.salvar(pid, p, motivo='cargo')
    p = db.carregar(pid)[0]
    assert servico.comprovantes_a_refazer(p) == [(1, 0, 0), (2, None, 0)]      # só os do formato antigo; o PDF anexado e os novos ficam
    assert 'Guardar de novo os comprovantes (2)' in cliente.get(f'/p/{pid}').text

    async def recapturar(br, p_, pid_, r, s, k, ctx):   # a mesma loja, a página inteira; a loja mostra outro preço hoje
        sha, rel = db.guardar_arquivo(pid_, f'novo_{k}.pdf', _pdf('27/11/2026, 10:30 Leite UHT Integral 1L R$ 5,49 ' + 'Descrição. ' * 30))
        s.fontes[k].evidencia = Evidencia(arquivo=rel, sha256=sha, url=s.fontes[k].evidencia.url, origem='navegador')
        s.precos[k] = 549
        return True, 'Loja Alfa: página guardada de novo. O preço mudou de R$ 5,58 para R$ 5,49 (vale o do comprovante novo).'

    async def recapturar_vaga(pid_, r, k):
        q = r.pesquisas[k]
        sha, rel = db.guardar_arquivo(pid_, 'vaga_nova.pdf', _pdf('27/11/2026, 10:31 Psicólogo Salário R$ 3.000,00 ' + 'Descrição da vaga. ' * 30))
        q.evidencia = Evidencia(arquivo=rel, sha256=sha, url=q.evidencia.url, origem='navegador')
        return True, 'página guardada de novo.'
    monkeypatch.setattr(servico, '_recapturar', recapturar)
    monkeypatch.setattr(servico, '_recapturar_vaga', recapturar_vaga)

    class Navegador:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

        class chromium:
            @staticmethod
            async def launch():
                class B:
                    async def close(self): pass
                return B()
    monkeypatch.setattr('playwright.async_api.async_playwright', lambda: Navegador())

    class Ctx:
        id, avisos = None, []
        def aviso(self, m): self.avisos.append(m)
        def progresso(self, *a): pass
    ctx = Ctx()
    res = asyncio.run(servico.guardar_de_novo_os_comprovantes(pid, ctx))
    p = db.carregar(pid)[0]
    assert res['versao'] and servico.comprovantes_a_refazer(p) == []
    assert p.rubricas[0].subitens[0].precos[0] == 549                                   # vale o preço de hoje
    assert not [a for a in verificar(p) if a.regra == 'R18' and a.gravidade == 'erro']
    assert ctx.avisos[0].startswith('2 de 2 comprovante(s) guardado(s) de novo no formato do navegador')
    assert [a for a in ctx.avisos if 'mudaram desde a pesquisa anterior' in a and 'R$ 5,58 para R$ 5,49' in a]
    assert 'Guardar de novo os comprovantes (' not in cliente.get(f'/p/{pid}').text
