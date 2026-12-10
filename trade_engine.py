import os
import logging
from solders.keypair import Keypair
from sol_trade_sdk import TradingClient, TradeConfig, TradeTokenType, SimpleBuyParams, SimpleSellParams, DexType
from settings_manager import get_settings

logger = logging.getLogger(__name__)
_client = None

def get_client():
    global _client
    if _client is None:
        rpc_url = os.getenv("SOLANA_RPC_URL")
        private_key = os.getenv("WALLET_PRIVATE_KEY", "")
        payer = Keypair.from_base58_string(private_key)
        swqos_configs = []
        trade_config = TradeConfig(rpc_url, swqos_configs)
        _client = TradingClient(payer, trade_config)
    return _client

async def buy_with_usdc(user_id: int, token_mint: str, amount_usdc: float) -> dict:
    settings = await get_settings(user_id)
    client = get_client()
    if hasattr(client.config, 'priority_fee_lamports'):
        client.config.priority_fee_lamports = settings.priority_fee_lamports

    # Anan muna buƙatar saka extension_params
    # Ana amfani da PumpSwap a matsayin misali, amma zaka iya canza shi zuwa Raydium
    extension_params = {"type": "PumpSwap", "params": {}}

    params = SimpleBuyParams(
        dex_type=DexType.PUMPSWAP,
        pay_with=TradeTokenType.USDC,
        amount=buy_amount = {"with_max_input": int(amount_usdc * 1_000_000)},
        mint=token_mint,
        slippage_basis_points=None if settings.auto_slippage else settings.slippage_bps,
        extension_params=extension_params
    )
    try:
        result = await client.buy(params)
        return {"success": True, "signature": result.signature}
    except Exception as e:
        return {"success": False, "error": str(e)}

async def sell_to_usdc(user_id: int, token_mint: str, amount_tokens: int) -> dict:
    settings = await get_settings(user_id)
    client = get_client()
    if hasattr(client.config, 'priority_fee_lamports'):
        client.config.priority_fee_lamports = settings.priority_fee_lamports

    # Hakanan a nan
    extension_params = {"type": "PumpSwap", "params": {}}

    params = SimpleSellParams(
        dex_type=DexType.PUMPSWAP,
        receive_as=TradeTokenType.USDC,
        input_mint=token_mint,
        amount=amount_tokens,
        slippage_basis_points=None if settings.auto_slippage else settings.slippage_bps,
        extension_params=extension_params
    )
    try:
        result = await client.sell(params)
        return {"success": True, "signature": result.signature}
    except Exception as e:
        return {"success": False, "error": str(e)}
