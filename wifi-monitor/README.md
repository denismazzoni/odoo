# Wi-Fi Monitor

Mostra a força do sinal Wi-Fi (RSSI, em dBm) e a velocidade de download/upload em tempo real.
Só usa a biblioteca padrão do Python 3.8+.

## Por que dois componentes

- **Sinal:** navegadores não expõem a força do Wi-Fi. A leitura é feita pelo sistema operacional,
  então o `server.py` precisa rodar **no aparelho que está no Wi-Fi**.
- **Velocidade:** o teste mede o caminho entre o navegador e um servidor de medição. Se o alvo for a
  própria máquina (`localhost`), o tráfego não passa pelo Wi-Fi e o número não serve. Use outro
  aparelho da rede, de preferência cabeado, como alvo.

## Como usar

1. No **outro aparelho** (cabeado, ex.: Raspberry Pi, NAS, PC de mesa):
   ```
   python3 server.py --host 0.0.0.0 --port 8000
   ```
   Anote o IP dele, ex.: `192.168.0.10`.
2. No **notebook** (no Wi-Fi):
   ```
   python3 server.py
   ```
   Abra `http://localhost:8000`.
3. Na caixa **Alvo do teste**, coloque `http://192.168.0.10:8000` e clique em **Iniciar teste contínuo**.

O painel de sinal funciona sem o passo 1; só a velocidade precisa do alvo remoto.

## Leitura do sinal por sistema

| Sistema | Fonte | Observação |
|---|---|---|
| Linux | `/proc/net/wireless` + `iw dev <if> link` | dBm direto |
| Windows | `netsh wlan show interfaces` | Só dá %; dBm é estimado (`%/2 − 100`) |
| macOS | `airport -I` | Removido no macOS 14.4+. Alternativa: Option + clique no ícone Wi-Fi |

## Escala de referência (dBm)

| Valor | Qualidade |
|---|---|
| ≥ −50 | Excelente |
| −60 a −51 | Muito bom |
| −67 a −61 | Bom |
| −70 a −68 | Razoável |
| −80 a −71 | Fraco |
| < −80 | Muito fraco |

## Limitações

- O teste é sequencial (download, depois upload) para não dividir a banda; não é idêntico a um
  speedtest com múltiplas conexões paralelas, então tende a ficar um pouco abaixo do pico.
- Servidor sem autenticação: use `--host 0.0.0.0` só em rede local confiável.
- Em Windows, o valor em dBm é aproximado.
