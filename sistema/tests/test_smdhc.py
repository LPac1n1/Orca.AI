"""Modelo pronto de órgão: SMDHC (Prefeitura de São Paulo), com as regras do "Guia de Emendas Parlamentares 2025" da Secretaria Municipal de
Direitos Humanos e Cidadania. É outro órgão que não a SEJC (Estado): aceita capturas de tela com a data, sites de salários e não pede pesquisa
item a item para material de consumo — então as regras da SEJC que dizem o contrário ficam desligadas nele, e entram as vedações da
Portaria 021/SMDHC/2023, o laudo do aluguel acima de R$ 5.000 e os lembretes do guia."""
from test_v07 import cliente, _novo   # noqa: F401
from test_diligencia_sejc import _pdf


def test_smdhc_entra_com_um_clique_e_aplica_as_regras_do_guia(cliente):
    from orcamento import db, orgaos
    from orcamento.calculo import verificar
    from orcamento.modelo import Evidencia, Fonte, Subitem
    pag = cliente.get('/orgaos').text
    assert 'Modelos prontos' in pag and 'SMDHC — Prefeitura de São Paulo (emendas parlamentares municipais)' in pag and 'action="/orgaos/modelo/smdhc-sp"' in pag
    r = cliente.post('/orgaos/modelo/smdhc-sp', follow_redirects=False)
    oid = int(r.headers['location'].split('?')[0].rsplit('/', 1)[-1])
    o = orgaos.ler(oid)
    assert (o.sigla, o.esfera, o.parametros.valor_do_plano, o.parametros.desembolso) == ('SMDHC-SP', 'municipal', 'ate_media', 'unica')
    assert not o.regras['R18'].ativa and not o.regras['R15'].ativa and [x.codigo for x in o.proprias][:4] == ['P01', 'P02', 'P03', 'P04']
    r = cliente.post('/orgaos/modelo/smdhc-sp', follow_redirects=False)                     # de novo: abre o que já existe, não duplica
    assert r.headers['location'].startswith(f'/orgaos/{oid}?') and len([x for x in orgaos.listar() if x['orgao'].sigla == 'SMDHC-SP']) == 1
    assert 'Já cadastrado: abrir' in cliente.get('/orgaos').text
    # um projeto da SMDHC: as vedações, o aluguel acima de R$ 5.000 e os lembretes aparecem; o comprovante "print" não é pendência
    pid = _novo(cliente)
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'material', 'nome': 'Despesas', 'regra': 'material', 'meses': '12'})
    p = db.carregar(pid)[0]
    p.orgao_id = oid
    sha, rel = db.guardar_arquivo(pid, 'antigo.pdf', _pdf('PESQUISA DE PREÇO | Loja | Tarifa | quantidade 1\n' + 'texto da página. ' * 20))
    fontes = [Fonte(nome=f'EMPRESA {k}', cnpj=c, data_pesquisa='2026-11-20', evidencia=Evidencia(arquivo=rel, sha256=sha, url='https://loja.exemplo/p', origem='navegador'))
              for k, c in enumerate(('11.222.333/0001-81', '11.444.777/0001-61', '45.997.418/0001-53'))]
    p.rubricas[0].subitens = [Subitem(descricao='Taxa bancária mensal', qtd=1, precos=[2000, 2100, 2200], valor_plano=2000, fontes=fontes),
                              Subitem(descricao='Aluguel da sala de oficinas', qtd=1, precos=[600000, 620000, 640000], valor_plano=600000,
                                      fontes=[f.model_copy(deep=True) for f in fontes])]
    db.salvar(pid, p)
    al = {(a.regra, a.gravidade) for a in verificar(db.carregar(pid)[0])}
    assert ('P01', 'atencao') in al and ('P04', 'atencao') in al and ('P05', 'atencao') in al and ('P08', 'atencao') in al
    assert not [a for a in al if a[0] == 'R18']                                          # a SMDHC aceita captura de tela com a data
    p.orgao_id = None                                                                     # o mesmo plano na SEJC (padrão): o formato antigo é pendência
    db.salvar(pid, p)
    assert ('R18', 'erro') in {(a.regra, a.gravidade) for a in verificar(db.carregar(pid)[0])}
