import os
from sol_trade_sdk import TradingClient, TradeConfig, SwqosConfig, SwqosRegion
from sol_trade_sdk.types import TradeTokenType, SimpleBuyParams, SimpleSellParams
from settings_manager import get_settings

_client: TradingClient | None = None

def get_client() -> TradingClient:
    global _client
    if _client is None:
        _client = TradingClient(
            rpc_url=os.getenv("SOLANA_RPC_URL"),
            private_key=os.getenv("WALLET_PRIVATE_KEY"),
            config=TradeConfig(swqos=SwqosConfig(region=SwqosRegion.DEFAULT)),
        )
    return _client

async def buy_with_usdc(user_id: int, token_mint: str, amount_usdc: float) -> dict:
    settings = await get_settings(user_id)
    client = get_client()
    client.config.priority_fee_lamports = settings.priority_fee_lamports

    params = SimpleBuyParams(
        input_token_type=TradeTokenType.USDC,
        input_token_amount=int(amount_usdc * 1_000_000),
        mint=token_mint,
        slippage_basis_points=None if settings.auto_slippage else settings.slippage_bps,
    )
    try:
        result = await client.buy(params)
        return {"success": True, "signature": result.signature}
    except Exception as e:
        return {"success": False, "error": str(e)}

async def sell_to_usdc(user_id: int, token_mint: str, amount_tokens: int) -> dict:
    settings = await get_settings(user_id)
    client = get_client()
    client.config.priority_fee_lamports = settings.priority_fee_lamports

    params = SimpleSellParams(
        input_mint=token_mint,
        output_token_type=TradeTokenType.USDC,
        amount=amount_tokens,
        slippage_basis_points=None if settings.auto_slippage else settings.slippage_bps,
    )
    try:
        result = await client.sell(params)
        return {"success": True, "signature": result.signature}
    except Exception as e:
        return {"success": False, "error": str(e)}
