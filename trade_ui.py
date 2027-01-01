import re
import html
import json
import asyncio
import logging
import math
import aiohttp
import hashlib
import weakref
from uuid import uuid4
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from settings_manager import get_settings
from trade_engine import buy_with_usdc, sell_to_usdc
from fund_manager import get_balances, get_token_balance_info
from tracker import record_buy, record_sell
from history import log_trade
from fee_manager import has_traded_before, record_trade
from price_feed import get_token_data
from limit_order import create_limit_order, get_limit_order_by_request_id
from keyboards import get_main_menu_keyboard

from decimal import Decimal, InvalidOperation, localcontext
from solders.pubkey import Pubkey

logger = logging.getLogger(__name__)
BALANCE_TIMEOUT = 8
_preview_locks = weakref.WeakValueDictionary()


def is_valid_token_mint(mint: str) -> bool:
    if not isinstance(mint, str):
        return False
    try:
        Pubkey.from_string(mint)
        return True
    except ValueError:
        return False


def preview_lock(update, context):
    key = (update.effective_user.id, context.user_data.get("trade_chat_id", update.effective_chat.id))
    lock = _preview_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _preview_locks[key] = lock
    return lock


def market_context(data):
    return json.dumps({
        key: data.get(key) for key in (
            "trade_session_id", "mint", "side", "trade_mode", "selected_amt",
            "slip",
        )
    }, sort_keys=True)


def limit_confirmation_context(data, user_id, chat_id, balance_snapshot=None):
    return json.dumps({
        "user_id": user_id,
        "chat_id": chat_id,
        "trade_session_id": data.get("trade_session_id"),
        "mint": data.get("mint"),
        "symbol": data.get("symbol", "TOKEN"),
        "side": data.get("side", "buy"),
        "trade_mode": data.get("trade_mode", "market"),
        "selected_amt": data.get("selected_amt", "$5"),
        "entry_mcap": data.get("entry_mcap", "Not Set"),
        "entry_mcap_value": data.get("entry_mcap_value"),
        "mcap": data.get("mcap"),
        "tps": data.get("tps", [{"pct": "Not Set", "token": "00%"}]),
        "sl": data.get("sl", "Not Set"),
        "sl_token_pct": data.get("sl_token_pct", "00%"),
        "sell_balance": balance_snapshot or {},
    }, sort_keys=True, separators=(",", ":"))


async def edit_entry_mcap_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if (context.user_data.get("side") == "sell"
            and context.user_data.get("trade_mode") == "limit"):
        await query.answer("SELL uses the current market cap.", show_alert=True)
        return "AWAIT_TOKEN"
    await query.answer()

    context.user_data["trade_chat_id"] = query.message.chat_id
    context.user_data["trade_message_id"] = query.message.message_id

    return "AWAIT_ENTRY_MCAP"


async def edit_entry_mcap_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    message = update.message
    raw = (message.text or "").strip()

    try:
        if len(raw) > 128 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
            raise InvalidOperation
        value = Decimal(raw)
        with localcontext() as decimal_context:
            decimal_context.prec = max(28, len(value.as_tuple().digits) + 3)
            market_cap = value * Decimal("1000")
        numeric_value = float(market_cap)
        if (not value.is_finite() or value <= 0
                or not math.isfinite(numeric_value) or numeric_value <= 0):
            raise InvalidOperation
    except (InvalidOperation, ValueError, OverflowError):
        try:
            await message.delete()
        except Exception:
            logger.warning("Failed to delete invalid Entry Mcap input", exc_info=True)
        return "AWAIT_ENTRY_MCAP"

    if market_cap >= Decimal("1000000000"):
        formatted = f"{market_cap / Decimal('1000000000'):.2f}B"
    elif market_cap >= Decimal("1000000"):
        formatted = f"{market_cap / Decimal('1000000'):.2f}M"
    elif market_cap >= Decimal("1000"):
        formatted = f"{market_cap / Decimal('1000'):.2f}K"
    else:
        formatted = f"{market_cap:.2f}"

    try:
        await message.delete()
    except Exception:
        logger.warning("Failed to delete valid Entry Mcap input", exc_info=True)

    context.user_data["entry_mcap"] = formatted
    context.user_data["entry_mcap_value"] = numeric_value

    return await show_limit_ui(update, context, existing_only=True)
    

def format_pct(value, kind):
    try:
        raw = str(value).strip().replace("%", "").replace(",", "")
        number = Decimal(raw)

        if not number.is_finite() or number < 1:
            return None

        if kind == "tp":
            return f"+{number:g}%"

        elif kind == "sl":
            if number > 100:
                return None
            return f"-{number:g}%"

        elif kind == "token":
            if number > 100:
                return None
            return f"{number:g}%"

        return None

    except (ValueError, TypeError, InvalidOperation):
        return None
        
def compact_number(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number < 0:
            return "Unknown"
        for threshold, suffix in (
            (Decimal("1000000000"), "B"),
            (Decimal("1000000"), "M"),
            (Decimal("1000"), "K"),
        ):
            if number >= threshold:
                return f"${number / threshold:.2f}{suffix}"
        return f"${number:,.2f}"
    except (ValueError, TypeError, InvalidOperation):
        return "Unknown"


def format_price(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0:
            return "Unknown"
        normal = format(number, "f")
        if number < Decimal("0.0001"):
            fractional = normal.split(".")[1]
            zeros = len(fractional) - len(fractional.lstrip("0"))
            if zeros >= 4:
                subscript = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
                return f"$0.0₍{str(zeros).translate(subscript)}₎{fractional.lstrip('0')}"
        return f"${normal}"
    except (ValueError, TypeError, InvalidOperation):
        return "Unknown"


def format_usdc(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid USDC balance")
    places = max(2, -amount.as_tuple().exponent)
    return f"${amount:,.{places}f}"


async def dashboard_header(update, context, *, balance_text=None, balance_snapshot=None, balance_as_of=None):
    data = context.user_data
    symbol = data.get("symbol") or "TOKEN"
    side = data.get("side", "buy")
    if getattr(update.effective_chat, "type", None) != "private":
        balance_text = "Hidden in group chats"
    elif balance_text is None:
        if side == "buy":
            try:
                balances = await asyncio.wait_for(
                    get_balances(update.effective_user.id, strict=True),
                    timeout=BALANCE_TIMEOUT,
                )
                if "error" in balances:
                    raise ValueError(balances["error"])
                balance_text = format_usdc(balances.get("usdc_exact", balances["usdc"]))
                balance_as_of = balances.get("balance_as_of")
            except Exception:
                logger.warning("Could not read USDC balance for trade menu", exc_info=True)
                balance_text = "Unavailable"
        else:
            info = await read_token_balance(
                update.effective_user.id, data.get("mint", ""), missing_as_zero=True
            )
            if balance_snapshot is not None:
                if info.get("success"):
                    balance_snapshot.update({
                        "status": "success",
                        "raw_amount": int(info["raw_amount"]),
                        "decimals": int(info["decimals"]),
                        "wallet_address": info["wallet_address"],
                    })
                elif info.get("account_missing"):
                    balance_snapshot["status"] = "missing"
                else:
                    balance_snapshot["status"] = "unavailable"
            if info.get("success"):
                balance_text = token_balance_text(info)
                balance_as_of = info.get("balance_as_of")
            elif info.get("account_missing"):
                balance_text = "0"
                balance_as_of = info.get("balance_as_of")
            else:
                logger.warning("Could not read token balance for trade menu: %s", info.get("error"))
                balance_text = "Unavailable"

    mint = str(data.get("mint") or "")
    ca_display = f"<code>{html.escape(mint)}</code>" if mint else ""
    text = (
        f"🪙{html.escape(str(data.get('token_name') or 'Unknown Token'))} ({html.escape(str(symbol))})\n"
        f"C.A: {ca_display}\n\n"
        f"🌐Mcap: {compact_number(data.get('mcap'))}\n"
        f"💧Liq.: {compact_number(data.get('liquidity'))}\n\n"
    )
    if balance_text not in ("Unavailable", "Hidden in group chats"):
        balance_note = "\nStandard SPL associated token account; balance may change."
        if balance_as_of:
            balance_note = (
                f"\nStandard SPL associated token account; retrieved {balance_as_of}; "
                "balance may change."
            )
    else:
        balance_note = ""
    if side == "buy":
        selected = str(data.get("selected_amt", "$5"))
        amount_text = selected.removeprefix("$").replace(",", "").strip()
        try:
            amount = Decimal(amount_text)
            if not amount.is_finite():
                raise InvalidOperation
            places = max(2, -amount.as_tuple().exponent)
            selected = f"${amount:,.{places}f}"
        except (InvalidOperation, ValueError):
            if not selected.startswith("$"):
                selected = "$" + selected
        return text + f"BUY {html.escape(str(symbol))}: {html.escape(selected)}\nAvailable Balance: {html.escape(str(balance_text))}" + html.escape(balance_note)
    return text + f"SELL {html.escape(str(symbol))} Token: {html.escape(str(balance_text))}" + html.escape(balance_note)


async def send_token_preview(update, context, *, enabled=None, locked=False):
    if not locked:
        async with preview_lock(update, context):
            return await send_token_preview(update, context, enabled=enabled, locked=True)
    data = context.user_data
    if enabled is None:
        enabled = (await get_settings(update.effective_user.id)).token_preview
    image_url = data.get("token_image")
    preview_id = data.get("token_preview_message_id")
    chat_id = data.get("trade_chat_id", update.effective_chat.id)
    if preview_id and (not enabled or not image_url or
                       data.get("token_preview_image") != image_url):
        try:
            deleted = await context.bot.delete_message(chat_id=chat_id, message_id=preview_id)
            if deleted is not True:
                logger.warning("Telegram did not confirm token preview deletion")
                return False
        except Exception:
            logger.warning("Could not delete token preview image", exc_info=True)
            return False
        data.pop("token_preview_message_id", None)
        data.pop("token_preview_image", None)
        preview_id = None

    if enabled and image_url and not preview_id:
        try:
            message = await context.bot.send_photo(chat_id=chat_id, photo=image_url)
            data["token_preview_message_id"] = message.message_id
            data["token_preview_image"] = image_url
        except Exception:
            logger.warning("Could not send token preview image", exc_info=True)
            return False
    return True
            

async def receive_token_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    try:
        cancel_limit_refresh(context)
        mint = update.message.text.strip()

        # Validate token address
        if len(mint) < 32:
            await update.message.reply_text(
                "❌ Invalid Token Address. Try again:"
            )
            return "AWAIT_TOKEN"

        chat_id = update.effective_chat.id

        # Delete token address prompt
        prompt_id = context.user_data.get("trade_prompt_id")

        if prompt_id:
            try:
                await context.bot.delete_message(
                    chat_id=chat_id,
                    message_id=prompt_id
                )
            except Exception:
                pass

        context.user_data.pop("trade_prompt_id", None)

        # Delete user's token address message
        try:
            await update.message.delete()
        except Exception:
            pass

        if not await send_token_preview(update, context, enabled=False):
            await update.message.reply_text(
                "❌ Could not remove token preview. Please try again.", do_quote=False
            )
            return "AWAIT_TOKEN"

        # Save token mint
        context.user_data["mint"] = mint

        # Fetch token information
        token_data = await get_token_data(mint)

        context.user_data["mcap"] = token_data.get("mcap", 0)
        context.user_data["price"] = token_data.get("price", 0)
        context.user_data["volume"] = token_data.get("volume", 0)
        context.user_data["liquidity"] = token_data.get("liquidity", 0)

        context.user_data["symbol"] = token_data.get(
            "symbol", mint[:4].upper()
        )
        context.user_data["token_name"] = token_data.get(
            "name", "Unknown Token"
        )
        context.user_data["token_image"] = token_data.get("image")

        # Delete old Trade Menu
        old_menu_id = context.user_data.get("trade_message_id")

        if old_menu_id:
            try:
                await context.bot.delete_message(
                    chat_id=chat_id,
                    message_id=old_menu_id
                )
            except Exception:
                pass

        context.user_data.pop("trade_message_id", None)

        # Send the optional token image before the trade menu.
        await send_token_preview(update, context)

        return await refresh_ui(
            update,
            context,
            is_new_message=True
        )

    except Exception as e:
        await update.message.reply_text(
            f"❌ Error processing token: `{e}`\n\nPlease try again.",
            parse_mode=ParseMode.MARKDOWN
        )
        return "AWAIT_TOKEN"
        

async def generate_tp_buttons(context):
    tps = context.user_data.get(
        "tps",
        [{"pct": "Not Set", "token": "00%"}]
    )

    buttons = []

    for i, tp in enumerate(tps):
        pct = tp.get("pct", "Not Set")
        token = tp.get("token", "00%")

        buttons.append([
            InlineKeyboardButton(
                f"🎯 TP{i + 1}: {pct}",
                callback_data=f"edit_tp_{i}"
            ),
            InlineKeyboardButton(
                token,
                callback_data=f"edit_tp_token_{i}"
            )
        ])

    return buttons
                

async def send_ui(update, context, text, buttons, is_new_message=False, existing_only=False, *, replace_on_failure=False):
    chat_id = update.effective_chat.id
    keyboard = InlineKeyboardMarkup(buttons)

    # Telegram ba ya karɓar saƙon text marar komai
    if not text:
        text = "\u2063"

    query = update.callback_query

    # Idan ana amfani da tsohon Trade Menu ta callback
    if query and query.message and not is_new_message:
        try:
            await query.message.edit_text(
                text=text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML
            )
            context.user_data["trade_message_id"] = query.message.message_id
            context.user_data["trade_chat_id"] = chat_id
            return True
        except Exception as e:
            if "Message is not modified" in str(e):
                return True
            if existing_only:
                raise

    # Idan akwai Trade Menu da aka ajiye
    old_id = context.user_data.get("trade_message_id")
    old_chat = context.user_data.get("trade_chat_id", chat_id)

    if old_id and not is_new_message:
        try:
            await context.bot.edit_message_text(
                chat_id=old_chat,
                message_id=old_id,
                text=text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML
            )
            return True
        except Exception as e:
            if "Message is not modified" in str(e):
                return True
            if existing_only:
                raise

    if existing_only:
        raise ValueError("Trade menu is no longer available")

    if replace_on_failure and old_id:
        deleted = await context.bot.delete_message(chat_id=old_chat, message_id=old_id)
        if deleted is not True:
            raise RuntimeError("Telegram did not confirm old trade menu deletion")
        context.user_data.pop("trade_message_id", None)

    # Idan babu tsohon menu, aika sabo
    message = await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=keyboard,
        parse_mode=ParseMode.HTML
    )

    context.user_data["trade_message_id"] = message.message_id
    context.user_data["trade_chat_id"] = chat_id

    return True
    
async def show_market_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False, *, existing_only=False, replace_on_failure=False):
    try:
        settings = await get_settings(update.effective_user.id)

        symbol = context.user_data.get("symbol", "TOKEN")
        mint = context.user_data.get("mint", "")
        side = context.user_data.get("side", "buy")
        trade_mode = context.user_data.get("trade_mode", "market")
        selected = context.user_data.get("selected_amt", "$5")
        slip = context.user_data.get("slip", 1.0)
        displayed_context = market_context(context.user_data)

        header = await dashboard_header(update, context)
        if side == "sell" and context.user_data.get("sell_input_error"):
            header += "\n\n" + html.escape(context.user_data["sell_input_error"])

        if side == "buy":
            amts = [
                InlineKeyboardButton(f"{'✅ ' if selected == '$5' else ''}$5", callback_data="val_$5"),
                InlineKeyboardButton(f"{'✅ ' if selected == '$10' else ''}$10", callback_data="val_$10"),
                InlineKeyboardButton(f"{'✅ ' if selected == '$15' else ''}$15", callback_data="val_$15"),
                InlineKeyboardButton(f"{'✅ ' if selected == '$20' else ''}$20", callback_data="val_$20"),
                InlineKeyboardButton(
                    f"{'✅ ' if selected not in ['$5', '$10', '$15', '$20'] else ''}✏️",
                    callback_data="custom_input_amt"
                )
            ]

            buttons = [
                [
                    InlineKeyboardButton(
                        f"{'💹 ' if trade_mode == 'market' else ''}MARKET",
                        callback_data="switch_mode_market"
                    ),
                    InlineKeyboardButton(
                        f"{'💹 ' if trade_mode == 'limit' else ''}LIMIT",
                        callback_data="switch_mode_limit"
                    )
                ],
                [
                    InlineKeyboardButton("🟢 Buy", callback_data="side_buy"),
                    InlineKeyboardButton("Sell", callback_data="side_sell")
                ],
                amts
            ]
        else:
            custom_selected = context.user_data.get("sell_custom_selected", False)
            percentages = ("25%", "50%", "75%", "100%")
            buttons = [
                [
                    InlineKeyboardButton(
                        f"{'💹 ' if trade_mode == 'market' else ''}MARKET",
                        callback_data="switch_mode_market"
                    ),
                    InlineKeyboardButton(
                        f"{'💹 ' if trade_mode == 'limit' else ''}LIMIT",
                        callback_data="switch_mode_limit"
                    )
                ],
                [
                    InlineKeyboardButton("Buy", callback_data="side_buy"),
                    InlineKeyboardButton("🔴 Sell", callback_data="side_sell")
                ],
                [
                    InlineKeyboardButton(
                        f"{'✅' if selected == pct and not custom_selected else ''}{pct}",
                        callback_data=f"val_{pct}",
                    )
                    for pct in percentages
                ] + [
                    InlineKeyboardButton(
                        f"{'✅' if custom_selected else ''}✏️",
                        callback_data="custom_input_amt",
                    )
                ]
            ]

        utility_row = [
            InlineKeyboardButton(
                "📊 Chart",
                url=f"https://dexscreener.com/solana/{mint}"
            )
        ]
        buttons.append(utility_row)

        buttons += [
            [
                InlineKeyboardButton("➖", callback_data="dec_slip"),
                InlineKeyboardButton(f"Slippage: {slip}%", callback_data="noop"),
                InlineKeyboardButton("➕", callback_data="inc_slip")
            ],
            [
                InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"),
                InlineKeyboardButton("🚀 Confirm", callback_data="confirm_market")
            ]
        ]

        await send_ui(update, context, header, buttons, is_new_message, existing_only, replace_on_failure=replace_on_failure)
        if displayed_context == market_context(context.user_data):
            context.user_data["market_confirmation"] = (
                update.effective_user.id, update.effective_chat.id,
                context.user_data.get("trade_message_id"), displayed_context,
            )

        return "AWAIT_TOKEN"

    except Exception as e:
        if replace_on_failure or existing_only:
            raise
        await update.effective_message.reply_text(
            f"❌ Error: `{e}`",
            parse_mode=ParseMode.MARKDOWN
        )
        return "AWAIT_TOKEN"


async def show_limit_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False, existing_only=False, *, dashboard_balance=None, balance_as_of=None, replace_on_failure=False):
    mint = context.user_data.get("mint", "")
    side = context.user_data.get("side", "buy")
    trade_mode = context.user_data.get("trade_mode", "market")

    sl = context.user_data.get("sl", "Not Set")
    sl_token_pct = context.user_data.get("sl_token_pct", "00%")
    tps = context.user_data.get("tps", [])

    selected_amt = context.user_data.get("selected_amt", "$5")
    entry_mcap = context.user_data.get("entry_mcap", "Not Set")
    request_ids = context.user_data.setdefault("limit_order_request_ids", {})
    chat_id = update.effective_chat.id
    session_id = context.user_data.get("trade_session_id") or context.user_data.get(
        "trade_prompt_id"
    ) or context.user_data.get("trade_message_id")
    request_key = f"{chat_id}:{session_id}:{side}:{mint}"
    balance_snapshot = {}
    header = await dashboard_header(
        update, context, balance_text=dashboard_balance,
        balance_snapshot=balance_snapshot, balance_as_of=balance_as_of,
    )
    if side == "sell" and dashboard_balance is not None:
        balance_snapshot.update(
            context.user_data.get(
                "limit_sell_balance_snapshot", {"status": "unavailable"}
            )
        )
    confirmation_context = limit_confirmation_context(
        context.user_data, update.effective_user.id, chat_id, balance_snapshot
    )
    active_confirmation = context.user_data.get("limit_order_confirmation")
    if (active_confirmation
            and active_confirmation.get("context") == confirmation_context):
        request_id = active_confirmation["request_id"]
    else:
        request_id = uuid4().hex
    if side == "sell":
        if (any(tp.get("pct") != "Not Set" for tp in tps)
                or sl != "Not Set"):
            header += "\n\n⚠️ TP/SL settings are saved but not executed by the limit engine."

    if context.user_data.get("limit_refresh_error"):
        header += f"\n\n{html.escape(str(context.user_data['limit_refresh_error']))}"

    buttons = [
        [
            InlineKeyboardButton(
                f"{'💹 ' if trade_mode == 'market' else ''}MARKET",
                callback_data="switch_mode_market"
            ),
            InlineKeyboardButton(
                f"{'💹 ' if trade_mode == 'limit' else ''}LIMIT",
                callback_data="switch_mode_limit"
            )
        ],
        [
            InlineKeyboardButton(
                "🟢 Buy" if side == "buy" else "Buy",
                callback_data="side_buy"
            ),
            InlineKeyboardButton(
                "🔴 Sell" if side == "sell" else "Sell",
                callback_data="side_sell"
            )
        ]
    ]

    if side == "buy":
        selected_amount = str(selected_amt).strip().replace("$", "")
        buttons.append([
            InlineKeyboardButton(
                f"{'✅ ' if selected_amount == '5' else ''}$5",
                callback_data="val_5"
            ),
            InlineKeyboardButton(
                f"{'✅ ' if selected_amount == '10' else ''}$10",
                callback_data="val_10"
            ),
            InlineKeyboardButton(
                f"{'✅ ' if selected_amount == '15' else ''}$15",
                callback_data="val_15"
            ),
            InlineKeyboardButton(
                f"{'✅ ' if selected_amount == '20' else ''}$20",
                callback_data="val_20"
            ),
            InlineKeyboardButton(
                f"{'✅ ' if selected_amount not in ['5', '10', '15', '20'] else ''}✏️",
                callback_data="custom_input_amt"
            )
        ])

        buttons.append([
            InlineKeyboardButton(
                f"Entry Mcap: {entry_mcap}",
                callback_data="edit_entry_mcap"
            )
        ])

    tp_buttons = await generate_tp_buttons(context)
    buttons.extend(tp_buttons)

    buttons.append([
        InlineKeyboardButton(f"🛑 SL: {sl}", callback_data="edit_sl"),
        InlineKeyboardButton(sl_token_pct, callback_data="edit_sl_token")
    ])

    row_add = []

    if len(tps) < 3:
        row_add.append(
            InlineKeyboardButton("＋ Add TP", callback_data="add_tp")
        )

    if len(tps) > 1:
        row_add.append(
            InlineKeyboardButton("－ Remove TP", callback_data="remove_tp")
        )

    row_add.append(
        InlineKeyboardButton(
            "📊 Chart",
            url=f"https://dexscreener.com/solana/{mint}"
        )
    )

    buttons.append(row_add)

    buttons.append([
        InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"),
        InlineKeyboardButton("🚀 Create Order", callback_data=f"confirm_limit_{request_id}"),
        InlineKeyboardButton("🔄", callback_data="refresh_ui")
    ])

    await send_ui(update, context, header, buttons, is_new_message, existing_only, replace_on_failure=replace_on_failure)
    if confirmation_context == limit_confirmation_context(
        context.user_data, update.effective_user.id, chat_id, balance_snapshot
    ):
        request_ids[request_key] = request_id
        context.user_data["limit_order_confirmation"] = {
            "request_id": request_id,
            "context": confirmation_context,
            "message_id": context.user_data.get("trade_message_id"),
            "sell_balance": balance_snapshot,
        }

    return "AWAIT_TOKEN"
    

async def read_token_balance(user_id, mint, *, missing_as_zero=False):
    try:
        request = (get_token_balance_info(user_id, mint, missing_as_zero=True)
                   if missing_as_zero else get_token_balance_info(user_id, mint))
        return await asyncio.wait_for(
            request, timeout=BALANCE_TIMEOUT
        )
    except asyncio.TimeoutError:
        return {"success": False, "error": "Token balance request timed out."}
    except Exception:
        logger.exception("Token balance request failed")
        return {"success": False, "error": "Token balance request failed."}


def token_balance_text(info):
    return format(Decimal(int(info["raw_amount"])).scaleb(-int(info["decimals"])), "f")


async def limit_sell_amount_start(update, context):
    query = update.callback_query
    await query.answer("SELL uses the available token balance.", show_alert=True)
    return "AWAIT_TOKEN"

async def limit_sell_amount_save(update, context):
    raw = update.message.text.strip()

    try:
        if len(raw) > 256 or not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)", raw):
            raise InvalidOperation
        amount = Decimal(raw)

        if not amount.is_finite() or amount <= 0:
            raise InvalidOperation

        mint = context.user_data.get("mint", "")
        if not mint:
            await update.message.reply_text("❌ Please select a token first.")
            return "AWAIT_TOKEN"
        info = await read_token_balance(
            update.effective_user.id, mint
        )

        if not info.get("success"):
            await update.message.reply_text("❌ Unable to read token balance. Please try again.")
            return "AWAIT_LIMIT_SELL_AMOUNT"

        decimals = int(info["decimals"])
        with localcontext() as decimal_context:
            decimal_context.prec = max(28, len(amount.as_tuple().digits) + decimals + 1)
            raw_amount = amount * (Decimal(10) ** decimals)

        if raw_amount != raw_amount.to_integral_value():
            raise InvalidOperation

        if raw_amount <= 0 or raw_amount > int(info["raw_amount"]):
            await update.message.reply_text(
                f"❌ Insufficient token balance.\n"
                f"Available: {token_balance_text(info)}"
            )
            try:
                await update.message.delete()
            except Exception:
                pass
            return "AWAIT_LIMIT_SELL_AMOUNT"

        if raw_amount > 2**63 - 1:
            await update.message.reply_text("❌ Quantity exceeds the order storage limit.")
            return "AWAIT_LIMIT_SELL_AMOUNT"

        raw_amount = int(raw_amount)
        context.user_data["limit_sell_amount_ui"] = str(amount)
        context.user_data["limit_sell_amount_raw"] = raw_amount
        context.user_data["limit_sell_amount_mint"] = mint
        context.user_data["limit_sell_amount_decimals"] = decimals
        context.user_data["limit_sell_decimals"] = decimals
        context.user_data["limit_sell_balance"] = token_balance_text(info)
        context.user_data.pop("limit_sell_amount_pending", None)

    except (InvalidOperation, ValueError):
        await update.message.reply_text(
            "❌ Invalid quantity. Enter a valid token amount."
        )
        try:
            await update.message.delete()
        except Exception:
            pass
        return "AWAIT_LIMIT_SELL_AMOUNT"

    try:
        await update.message.delete()
    except Exception:
        pass

    return await refresh_ui(update, context)

async def refresh_ui(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    is_new_message=False,
    *,
    existing_only=False,
    replace_on_failure=False
):
    mode = context.user_data.get("trade_mode", "market")

    if mode == "market":
       result = await show_market_ui(
            update, context, is_new_message, existing_only=existing_only,
            replace_on_failure=replace_on_failure
        )
       if (context.user_data.get("side") == "sell"
               and context.user_data.get("sell_custom_selected")
               and not context.user_data.get("selected_amt")):
           return "AWAIT_CUSTOM_AMT"
       return result
    elif mode == "limit":
        return await show_limit_ui(
            update, context, is_new_message, existing_only=existing_only,
            replace_on_failure=replace_on_failure
        )

    return "AWAIT_TOKEN"


def cancel_limit_refresh(context):
    data = context.user_data
    task = data.pop("limit_refresh_task", None)
    data.pop("limit_refresh_inflight", None)
    if task and not task.done():
        task.cancel()


async def refresh_limit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = context.user_data
    if data.get("limit_refresh_inflight"):
        await query.answer()
        return None

    guard = object()
    data["limit_refresh_inflight"] = guard
    try:
        await query.answer()
        if data.get("trade_mode", "market") != "limit":
            try:
                await show_market_ui(update, context, existing_only=True)
            except Exception:
                logger.exception("Could not refresh market menu")
            data.pop("limit_refresh_inflight", None)
            return None

        message_id = query.message.message_id
        mint = data.get("mint")
        side = data.get("side", "buy")
        if data.get("trade_message_id") != message_id or data.get("limit_view_closed"):
            data.pop("limit_refresh_inflight", None)
            return None
        task = context.application.create_task(
            _refresh_limit_data(update, context, guard, message_id, mint, side),
            update=update,
        )
        data["limit_refresh_task"] = task
    except Exception:
        if data.get("limit_refresh_inflight") is guard:
            data.pop("limit_refresh_inflight", None)
        raise
    return None


async def _refresh_limit_data(update, context, guard, message_id, mint, side):
    query = update.callback_query
    data = context.user_data
    try:
        async def token_data():
            if not mint:
                raise ValueError("No token selected")
            return await asyncio.wait_for(
                get_token_data(mint, raise_on_error=True), timeout=BALANCE_TIMEOUT
            )

        requests = [
            token_data(),
            asyncio.wait_for(get_balances(query.from_user.id, strict=True), timeout=BALANCE_TIMEOUT),
        ]
        if side == "sell" and mint:
            requests.append(read_token_balance(query.from_user.id, mint, missing_as_zero=True))

        results = await asyncio.gather(*requests, return_exceptions=True)
        if (data.get("limit_refresh_inflight") is not guard
                or data.get("trade_message_id") != message_id
                or data.get("limit_view_closed")
                or data.get("trade_mode") != "limit"
                or data.get("mint") != mint
                or data.get("side", "buy") != side):
            return None

        errors = []
        token = results[0]
        if isinstance(token, Exception):
            logger.warning("LIMIT token refresh failed: %s", token)
            errors.append("token data")
        else:
            async with preview_lock(update, context):
                if (data.get("limit_refresh_inflight") is not guard
                        or data.get("trade_message_id") != message_id
                        or data.get("limit_view_closed")
                        or data.get("trade_mode") != "limit"
                        or data.get("mint") != mint
                        or data.get("side", "buy") != side):
                    return None
                old_image = data.get("token_image")
                for key, source in (
                    ("mcap", "mcap"), ("price", "price"), ("volume", "volume"),
                    ("liquidity", "liquidity"), ("symbol", "symbol"),
                    ("token_name", "name"), ("token_image", "image"),
                ):
                    data[key] = token.get(source)
                if old_image != data.get("token_image") and data.get("token_preview_message_id"):
                    await send_token_preview(update, context, locked=True)

        balances = results[1]
        balance_as_of = None
        try:
            if isinstance(balances, Exception):
                raise ValueError(str(balances))
            if balances.get("error"):
                raise ValueError(balances["error"])
            data["balance_text"] = format_usdc(balances.get("usdc_exact", balances["usdc"]))
            if side == "buy":
                balance_as_of = balances.get("balance_as_of")
        except (ValueError, KeyError, TypeError, InvalidOperation):
            logger.warning("LIMIT USDC balance refresh failed: %s", balances)
            errors.append("USDC balance")
            data["balance_text"] = "Unavailable"

        if side == "sell" and mint:
            info = results[2]
            if not isinstance(info, Exception) and info.get("account_missing"):
                data["limit_sell_balance"] = "0"
                data["limit_sell_balance_snapshot"] = {"status": "missing"}
                balance_as_of = info.get("balance_as_of")
            elif isinstance(info, Exception) or not info.get("success"):
                logger.warning("LIMIT token balance refresh failed: %s", info)
                errors.append("token balance")
                data["limit_sell_balance"] = "Unavailable"
                data["limit_sell_balance_snapshot"] = {"status": "unavailable"}
            else:
                data["limit_sell_balance"] = token_balance_text(info)
                balance_as_of = info.get("balance_as_of")
                data["limit_sell_decimals"] = info["decimals"]
                data["limit_sell_balance_snapshot"] = {
                    "status": "success",
                    "raw_amount": int(info["raw_amount"]),
                    "decimals": int(info["decimals"]),
                    "wallet_address": info["wallet_address"],
                }

        data["limit_refresh_error"] = (
            "⚠️ Could not refresh: " + ", ".join(errors) if errors else ""
        )
        if (data.get("limit_refresh_inflight") is guard
                and data.get("trade_message_id") == message_id
                and not data.get("limit_view_closed")
                and data.get("trade_mode") == "limit"
                and data.get("mint") == mint
                and data.get("side", "buy") == side):
            if side == "sell":
                balance_text = data.get("limit_sell_balance", "Unavailable") if mint else "Unavailable"
            else:
                balance_text = data["balance_text"]
            await show_limit_ui(
                update, context, existing_only=True, dashboard_balance=balance_text,
                balance_as_of=balance_as_of,
            )
    except Exception:
        logger.exception("LIMIT refresh failed")
    finally:
        if data.get("limit_refresh_inflight") is guard:
            data.pop("limit_refresh_inflight", None)
        if data.get("limit_refresh_task") is asyncio.current_task():
            data.pop("limit_refresh_task", None)


async def switch_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    cancel_limit_refresh(context)
    await query.answer()

    mode = query.data.replace("switch_mode_", "")
    if mode != "market" and not context.user_data.get("selected_amt"):
        context.user_data["sell_custom_selected"] = False
        context.user_data.pop("sell_input_error", None)
    context.user_data["trade_mode"] = mode

    return await refresh_ui(update, context)

async def trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, *, answered=False) -> str:
    query = update.callback_query
    if not answered:
        await query.answer()

    # Reset previous trade session
    cancel_limit_refresh(context)
    if not await send_token_preview(update, context, enabled=False):
        await query.message.reply_text("❌ Could not remove token preview. Please try again.")
        return "AWAIT_TOKEN" if context.user_data.get("trade_message_id") else ConversationHandler.END
    context.user_data.clear()

    # Default trade settings
    context.user_data["trade_mode"] = "market"
    context.user_data["side"] = "buy"
    context.user_data["trade_session_id"] = uuid4().hex
    context.user_data["toggle"] = "mcap"
    context.user_data["selected_amt"] = "$5"
    context.user_data["slip"] = 1.0
    context.user_data["tps"] = [
    {"pct": "Not Set", "token": "00%"}]
    context.user_data["sl"] = "Not Set"
    context.user_data["sl_token_pct"] = "00%"

    return await show_market_ui(update, context)
async def back_to_trade(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    cancel_limit_refresh(context)
    await query.answer()

    if not await send_token_preview(update, context, enabled=False):
        await query.message.reply_text("❌ Could not remove token preview. Please try again.")
        return "AWAIT_TOKEN"
    context.user_data.pop("trade_message_id", None)
    await query.edit_message_text(
        "🏠 **FlashBot Main Menu**",
        reply_markup=get_main_menu_keyboard(),
        parse_mode=ParseMode.MARKDOWN,
    )
    return ConversationHandler.END

# ================= 3. HANDLERS =================

async def custom_amount_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()

    if (context.user_data.get("trade_mode", "market") == "market"
            and context.user_data.get("side") == "sell"):
        context.user_data["selected_amt"] = ""
        context.user_data["sell_custom_selected"] = True
        context.user_data.pop("sell_input_error", None)
        await refresh_ui(update, context, existing_only=True)
    return "AWAIT_CUSTOM_AMT"


async def select_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()

    context.user_data["selected_amt"] = query.data.replace("val_", "")
    if context.user_data.get("side") == "sell":
        context.user_data["sell_custom_selected"] = False
        context.user_data.pop("sell_input_error", None)

    if context.user_data.get("side") != "sell":
        await send_token_preview(update, context)

    # Refresh Trade Menu so the checkmark moves
    return await refresh_ui(update, context)


async def custom_amount_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    is_sell = (context.user_data.get("trade_mode", "market") == "market"
               and context.user_data.get("side") == "sell")
    amount = update.message.text.strip()
    if is_sell:
        amount = amount.removesuffix("%").strip()
    else:
        amount = amount.replace("$", "").replace(",", "")

    try:
        value = float(amount)
        if not math.isfinite(value) or value <= 0 or (is_sell and value > 100):
            raise ValueError
    except (ValueError, TypeError):
        try:
            await update.message.delete()
        except Exception:
            pass
        if is_sell:
            context.user_data["sell_input_error"] = "Enter a percentage greater than 0 and at most 100."
            await refresh_ui(update, context, existing_only=True)
        return "AWAIT_CUSTOM_AMT"

    # Delete user's amount message
    try:
        await update.message.delete()
    except Exception:
        pass

    if is_sell:
        context.user_data["selected_amt"] = f"{int(value) if value.is_integer() else value}%"
        context.user_data["sell_custom_selected"] = True
        context.user_data.pop("sell_input_error", None)
        return await refresh_ui(update, context, existing_only=True)

    context.user_data["selected_amt"] = f"${value:g}"

    await send_token_preview(update, context)

    # Refresh existing Trade Menu
    return await refresh_ui(update, context)    

# ==================================
# TP & SL LOGIC - KEEP TRADE MENU VISIBLE
# ==================================

# ---------- TP START ----------

async def edit_tp_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if context.user_data.get("trade_mode", "market") != "limit":
        await query.answer("TP/SL is only available for LIMIT orders.", show_alert=True)
        return "AWAIT_TOKEN"
    await query.answer()

    idx = int(query.data.replace("edit_tp_", ""))
    tps = context.user_data.get("tps", [])

    if idx < 0 or idx >= len(tps):
        return "AWAIT_TOKEN"

    context.user_data["editing_tp_index"] = idx
    context.user_data["trade_message_id"] = query.message.message_id
    context.user_data["trade_chat_id"] = query.message.chat_id

    return "AWAIT_TP_PRICE"


async def edit_tp_token_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if context.user_data.get("trade_mode", "market") != "limit":
        await query.answer("TP/SL is only available for LIMIT orders.", show_alert=True)
        return "AWAIT_TOKEN"
    await query.answer()

    idx = int(query.data.replace("edit_tp_token_", ""))
    tps = context.user_data.get("tps", [])

    if idx < 0 or idx >= len(tps):
        return "AWAIT_TOKEN"

    context.user_data["editing_tp_index"] = idx
    context.user_data["temp_tp_price"] = tps[idx]["pct"]
    context.user_data["trade_message_id"] = query.message.message_id
    context.user_data["trade_chat_id"] = query.message.chat_id

    return "AWAIT_TP_TOKEN"


# ---------- TP SAVE ----------
async def edit_tp_price_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = format_pct(update.message.text, "tp")

    if not val:
        await update.message.reply_text(
            "❌ Invalid TP Price.\n"
            "Please enter a number from 1% upwards."
        )
        try:
            await update.message.delete()
        except Exception:
            pass
        return "AWAIT_TP_PRICE"

    try:
        await update.message.delete()
    except Exception:
        pass

    context.user_data["temp_tp_price"] = val
    return "AWAIT_TP_TOKEN"

async def edit_tp_token_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = format_pct(update.message.text, "token")

    if not val:
        await update.message.reply_text(
            "❌ Invalid Token Allocation.\n"
            "Enter a value between 1% and 100%."
        )
        try:
            await update.message.delete()
        except Exception:
            pass
        return "AWAIT_TP_TOKEN"

    new_token_val = float(val.replace("%", ""))
    idx = context.user_data.get("editing_tp_index")
    tps = context.user_data.get("tps", [])

    if idx is None or idx < 0 or idx >= len(tps):
        await update.message.reply_text("❌ TP session expired. Please try again.")
        try:
            await update.message.delete()
        except Exception:
            pass
        return "AWAIT_TOKEN"

    current_total = 0

    for i, tp in enumerate(tps):
        if i != idx:
            token = tp.get("token", "00%")
            if token != "00%":
                current_total += float(token.replace("%", ""))

    if current_total + new_token_val > 100:
        await update.message.reply_text(
            f"❌ Total TP allocation cannot exceed 100%.\n"
            f"Already allocated: {current_total}%.\n"
            f"Maximum available: {100 - current_total}%."
        )
        try:
            await update.message.delete()
        except Exception:
            pass
        return "AWAIT_TP_TOKEN"

    try:
        await update.message.delete()
    except Exception:
        pass

    tps[idx] = {
        "pct": context.user_data["temp_tp_price"],
        "token": val
    }

    context.user_data["tps"] = tps
    context.user_data.pop("temp_tp_price", None)
    context.user_data.pop("editing_tp_index", None)

    return await refresh_ui(update, context)
    
# ---------- SL START ----------

async def edit_sl_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if context.user_data.get("trade_mode", "market") != "limit":
        await query.answer("TP/SL is only available for LIMIT orders.", show_alert=True)
        return "AWAIT_TOKEN"
    await query.answer()

    # Preserve existing SL allocation
    context.user_data["temp_sl_price"] = context.user_data.get(
        "sl", "Not Set"
    )

    context.user_data["trade_message_id"] = query.message.message_id
    context.user_data["trade_chat_id"] = query.message.chat_id

    return "AWAIT_SL_PRICE"
    

async def edit_sl_token_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if context.user_data.get("trade_mode", "market") != "limit":
        await query.answer("TP/SL is only available for LIMIT orders.", show_alert=True)
        return "AWAIT_TOKEN"
    await query.answer()

    context.user_data["temp_sl_price"] = context.user_data.get(
        "sl", "Not Set"
    )

    context.user_data["trade_message_id"] = query.message.message_id
    context.user_data["trade_chat_id"] = query.message.chat_id

    return "AWAIT_SL_TOKEN"

# ---------- SL SAVE ----------

async def edit_sl_price_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = format_pct(update.message.text, "sl")

    if not val:
        await update.message.reply_text(
            "❌ Invalid SL Price.\n"
            "Please enter a value between 1% and 100%."
        )
        try:
            await update.message.delete()
        except Exception:
            pass
        return "AWAIT_SL_PRICE"

    try:
        await update.message.delete()
    except Exception:
        pass

    context.user_data["temp_sl_price"] = val
    return "AWAIT_SL_TOKEN"

async def edit_sl_token_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = format_pct(update.message.text, "token")

    if not val:
        await update.message.reply_text(
            "❌ Invalid SL Token Allocation.\n"
            "Enter a value between 1% and 100%."
        )
        try:
            await update.message.delete()
        except Exception:
            pass
        return "AWAIT_SL_TOKEN"

    try:
        await update.message.delete()
    except Exception:
        pass

    context.user_data["sl"] = context.user_data.get(
        "temp_sl_price", "Not Set"
    )
    context.user_data["sl_token_pct"] = val

    context.user_data.pop("temp_sl_price", None)

    return await refresh_ui(update, context)
    
# --- ADD/REMOVE TP ---

async def add_tp_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if context.user_data.get("trade_mode", "market") != "limit":
        await query.answer("TP/SL is only available for LIMIT orders.", show_alert=True)
        return "AWAIT_TOKEN"

    tps = context.user_data.get("tps", [])

    current_total = 0
    for tp in tps:
        token = tp.get("token", "00%")
        if token != "00%":
            current_total += float(token.replace("%", ""))

    if len(tps) >= 3:
        await query.answer("Maximum 3 TP allowed.", show_alert=True)
        return "AWAIT_TOKEN"

    if current_total >= 100:
        await query.answer(
            "You have already allocated 100% of your tokens.",
            show_alert=True
        )
        return "AWAIT_TOKEN"

    await query.answer()

    previous_index = context.user_data.get("editing_tp_index")
    tps.append({"pct": "Not Set", "token": "00%"})
    context.user_data["tps"] = tps

    idx = len(tps) - 1
    context.user_data["editing_tp_index"] = idx

    if context.user_data.get("trade_mode") == "limit":
        try:
            await refresh_ui(update, context, existing_only=True)
        except Exception:
            tps.pop()
            if previous_index is None:
                context.user_data.pop("editing_tp_index", None)
            else:
                context.user_data["editing_tp_index"] = previous_index
            raise
        return "AWAIT_TP_PRICE"

    return await refresh_ui(update, context)

async def remove_tp_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if context.user_data.get("trade_mode", "market") != "limit":
        await query.answer("TP/SL is only available for LIMIT orders.", show_alert=True)
        return "AWAIT_TOKEN"
    await query.answer()

    tps = context.user_data.get("tps", [])

    if len(tps) > 1:
        tps.pop()
        context.user_data["tps"] = tps

    return await refresh_ui(update, context)

# --- OTHER HANDLERS ---
async def adjust_slippage(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    action = query.data
    current_slip = context.user_data.get("slip", 1.0)
    
    if action == "inc_slip":
        current_slip += 0.5
    elif action == "dec_slip":
        current_slip -= 0.5
        
    current_slip = max(0.1, min(current_slip, 50.0))
    context.user_data["slip"] = current_slip
    return await refresh_ui(update, context)

async def noop_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    return await refresh_ui(update, context)

async def edit_tp_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    return await refresh_ui(update, context)

async def cancel_conv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    cancel_limit_refresh(context)
    try:
        if update.message:
            await update.message.delete()
    except Exception:
        pass

    context.user_data.pop("temp_tp_price", None)
    context.user_data.pop("temp_sl_price", None)

    try:
        return await refresh_ui(update, context, replace_on_failure=True)
    except Exception:
        logger.exception("Could not restore trade menu after cancellation")
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text="❌ Could not restore the trade menu. Please try again.",
        )
        return "AWAIT_TOKEN"
    

async def not_ready(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer("This feature is coming soon!", show_alert=True)
    return await refresh_ui(update, context)

async def confirm_trade(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    uid = query.from_user.id
    expected = context.user_data.get("market_confirmation")
    current = (uid, update.effective_chat.id, query.message.message_id, market_context(context.user_data))
    if expected != current or context.user_data.get("trade_message_id") != query.message.message_id:
        await query.answer()
        await query.message.reply_text("❌ This trade menu is stale. Use the current trade menu.")
        return "AWAIT_TOKEN"
    context.user_data.pop("market_confirmation", None)
    mint = context.user_data.get("mint")
    side = context.user_data.get("side", "buy")
    amount_str = str(context.user_data.get("selected_amt", "$5")).strip()
    if not is_valid_token_mint(mint):
        await query.answer()
        await query.edit_message_text(
            "❌ Missing or invalid token address. Please send a valid Solana token mint address:"
        )
        return "AWAIT_TOKEN"
    if side not in ("buy", "sell"):
        await query.answer()
        await query.edit_message_text("❌ Invalid trade side.")
        return ConversationHandler.END
    if side == "sell" and not amount_str.endswith("%"):
        await query.answer("Select a sell percentage first.", show_alert=True)
        if context.user_data.get("sell_custom_selected"):
            return "AWAIT_CUSTOM_AMT"
        return "AWAIT_TOKEN"
    await query.answer()
    slip = float(context.user_data.get("slip", 1.0))

    await query.edit_message_text(
        f"⏳ Processing {side.upper()}...\n\nPlease wait."
    )

    try:
        if side == "buy":
            amount_text = amount_str.replace("$", "").strip()
            amount_usdc = float(amount_text)

            if amount_usdc <= 0:
                raise ValueError("Buy amount must be greater than zero.")

            res = await buy_with_usdc(uid, mint, amount_usdc)

        else:
            sell_pct = float(amount_str.replace("%", "").strip())

            if not 0 < sell_pct <= 100:
                raise ValueError("Sell percentage must be greater than 0% and at most 100%.")

            info = await read_token_balance(uid, mint, missing_as_zero=True)
            if not info.get("success"):
                message = ("❌ No token balance available in your wallet."
                           if info.get("account_missing")
                           else "❌ Unable to read token balance. Please try again.")
                await query.edit_message_text(message)
                return ConversationHandler.END
            token_balance = int(info["raw_amount"])

            if not token_balance or token_balance <= 0:
                await query.edit_message_text(
                    "❌ No token balance available in your wallet."
                )
                return ConversationHandler.END
            numerator, denominator = Decimal(str(sell_pct)).as_integer_ratio()
            amount_tokens = token_balance * numerator // (denominator * 100)

            if amount_tokens <= 0:
                raise ValueError("Sell amount is too small.")

            res = await sell_to_usdc(uid, mint, amount_tokens)

        if not isinstance(res, dict) or not res.get("success"):
            error = res.get("error", "Trade failed.") if isinstance(res, dict) else "Invalid trade response."
            await query.edit_message_text(
                f"❌ {side.upper()} FAILED\n\n{error}"
            )
            return ConversationHandler.END

        signature = res.get("signature", "Not provided")

        await query.edit_message_text(
            f"✅ {side.upper()} REQUEST SUBMITTED\n\n"
            f"Token: `{mint}`\n"
            f"Transaction: `{signature}`\n\n"
            f"Check transaction confirmation before assuming the trade is complete.",
            parse_mode=ParseMode.MARKDOWN
        )

        return ConversationHandler.END

    except ValueError as e:
        await query.edit_message_text(f"❌ Invalid amount: {e}")
        return ConversationHandler.END

    except Exception:
        import logging
        logging.exception("FlashBot trade execution error")

        await query.edit_message_text(
            "❌ Trade could not be completed.\n"
            "Please check your wallet balance and try again."
        )
        return ConversationHandler.END
            
async def confirm_limit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    data = context.user_data
    if data.get("limit_order_inflight"):
        await query.answer("Order creation is already in progress.")
        return None

    guard = object()
    data["limit_order_inflight"] = guard
    try:
        cancel_limit_refresh(context)
        await query.answer()
        uid = query.from_user.id
        callback_request_id = query.data.removeprefix("confirm_limit_")
        if re.fullmatch(r"[0-9a-f]{32}", callback_request_id):
            existing = await get_limit_order_by_request_id(uid, callback_request_id)
            if existing:
                data["limit_view_closed"] = True
                await query.edit_message_text(
                    f"✅ Limit order #{existing['id']} already exists "
                    f"(status: {existing['status']}). Check Orders for details."
                )
                return ConversationHandler.END
        mint = data.get("mint")
        symbol = data.get("symbol", "TOKEN")
        side = data.get("side", "buy")

        if not is_valid_token_mint(mint):
            await query.message.reply_text(
                "❌ Missing or invalid token address. "
                "Please send a valid Solana token mint address:"
            )
            return "AWAIT_TOKEN"
        if side not in ("buy", "sell"):
            await query.message.reply_text("❌ Invalid order side.")
            return "AWAIT_TOKEN"

        if not query.message:
            await query.answer("Unable to identify the order request.", show_alert=True)
            return "AWAIT_TOKEN"
        request_ids = data.get("limit_order_request_ids", {})
        chat_id = query.message.chat_id
        session_id = data.get("trade_session_id") or data.get("trade_prompt_id") or data.get(
            "trade_message_id"
        )
        expected_request_id = request_ids.get(f"{chat_id}:{session_id}:{side}:{mint}", "")
        request_id = query.data.removeprefix("confirm_limit_")
        if not re.fullmatch(r"[0-9a-f]{32}", request_id):
            request_id = expected_request_id
        if not re.fullmatch(r"[0-9a-f]{32}", request_id):
            request_identity = ":".join((
                "flashbot-limit-v1",
                str(uid),
                str(chat_id),
                str(query.message.message_id),
                side,
                mint,
            ))
            request_id = hashlib.sha256(request_identity.encode("utf-8")).hexdigest()
        existing = await get_limit_order_by_request_id(uid, request_id)
        if existing:
            data["limit_view_closed"] = True
            await query.edit_message_text(
                f"✅ Limit order #{existing['id']} already exists "
                f"(status: {existing['status']}). Check Orders for details."
            )
            return ConversationHandler.END
        active_confirmation = data.get("limit_order_confirmation")
        if re.fullmatch(r"[0-9a-f]{32}", callback_request_id):
            current_context = limit_confirmation_context(
                data, uid, chat_id, active_confirmation.get("sell_balance")
                if active_confirmation else None
            )
            if (
                not active_confirmation
                or callback_request_id != active_confirmation.get("request_id")
                or active_confirmation.get("context") != current_context
                or active_confirmation.get("message_id") != query.message.message_id
                or data.get("trade_message_id") != query.message.message_id
                or callback_request_id != expected_request_id
            ):
                await query.message.reply_text(
                    "❌ This order button is stale or its settings changed. "
                    "Review the current trade menu before continuing."
                )
                return "AWAIT_TOKEN"

        amount_usdc = 0
        amount_tokens = 0
        if side == "buy":
            try:
                entry_mcap = float(data.get("entry_mcap_value") or 0)
            except (ValueError, TypeError, OverflowError):
                entry_mcap = 0
            if not math.isfinite(entry_mcap) or entry_mcap <= 0:
                await query.message.reply_text("❌ Please set Entry Mcap first.")
                return "AWAIT_TOKEN"
            try:
                amount_usdc = float(str(data.get("selected_amt", "$5")).replace("$", "").strip())
                if not math.isfinite(amount_usdc) or amount_usdc <= 0:
                    raise ValueError
            except ValueError:
                await query.message.reply_text("❌ Invalid Buy Amount.")
                return "AWAIT_TOKEN"
        else:
            sell_settings = json.dumps([
                uid, mint, data.get("tps", [{"pct": "Not Set", "token": "00%"}]),
                str(data.get("sl", "Not Set")), str(data.get("sl_token_pct", "00%")),
            ], sort_keys=True, separators=(",", ":"))
            prepared = data.get("limit_sell_prepared")
            if prepared and prepared["settings"] != sell_settings:
                await query.message.reply_text(
                    "❌ Order settings changed after an uncertain submission. "
                    "Check Orders and start a new trade."
                )
                return "AWAIT_TOKEN"
            info = await read_token_balance(uid, mint)
            if not info.get("success"):
                await query.message.reply_text("❌ Unable to read token balance. Please try again.")
                return "AWAIT_TOKEN"
            if (re.fullmatch(r"[0-9a-f]{32}", callback_request_id)
                    and getattr(update.effective_chat, "type", None) == "private"):
                shown_balance = (active_confirmation or {}).get("sell_balance", {})
                if (
                    shown_balance.get("status") != "success"
                    or int(info.get("raw_amount", -1)) != shown_balance.get("raw_amount")
                    or int(info.get("decimals", -1)) != shown_balance.get("decimals")
                    or info.get("wallet_address") != shown_balance.get("wallet_address")
                ):
                    await query.message.reply_text(
                        "❌ Token balance changed since this order menu was shown. "
                        "Refresh the menu before continuing."
                    )
                    return "AWAIT_TOKEN"
            try:
                balance = int(info["raw_amount"])
                decimals = int(info["decimals"])
                wallet_address = info["wallet_address"]
                if balance <= 0 or not 0 <= decimals <= 255 or not wallet_address:
                    raise ValueError
            except (KeyError, TypeError, ValueError, OverflowError):
                await query.message.reply_text("❌ No valid token balance is available to sell.")
                return "AWAIT_TOKEN"
            if prepared:
                amount_tokens = prepared["amount_tokens"]
                entry_mcap = prepared["entry_mcap"]
                if (balance != amount_tokens or decimals != prepared["decimals"]
                        or wallet_address != prepared["wallet_address"]):
                    await query.message.reply_text("❌ Wallet, balance or decimals changed. Check your orders.")
                    return "AWAIT_TOKEN"
            else:
                if balance > 2**63 - 1:
                    await query.message.reply_text("❌ Token balance exceeds the order storage limit.")
                    return "AWAIT_TOKEN"
                try:
                    token = await asyncio.wait_for(
                        get_token_data(mint, raise_on_error=True), timeout=BALANCE_TIMEOUT
                    )
                    entry_mcap = float(token["mcap"])
                    if not math.isfinite(entry_mcap) or entry_mcap <= 0:
                        raise ValueError("Invalid market cap")
                except (KeyError, TypeError, ValueError, OverflowError,
                        asyncio.TimeoutError, aiohttp.ClientError) as e:
                    logger.warning("Unable to obtain LIMIT SELL market cap: %s", e)
                    await query.message.reply_text("❌ Unable to obtain market data. Please try again.")
                    return "AWAIT_TOKEN"
                amount_tokens = balance
                prepared = {
                    "settings": sell_settings, "amount_tokens": amount_tokens,
                    "decimals": decimals, "entry_mcap": entry_mcap,
                    "wallet_address": wallet_address,
                }
            if (data.get("mint") != mint or data.get("side", "buy") != side
                    or sell_settings != json.dumps([
                        uid, mint, data.get("tps", [{"pct": "Not Set", "token": "00%"}]),
                        str(data.get("sl", "Not Set")), str(data.get("sl_token_pct", "00%")),
                    ], sort_keys=True, separators=(",", ":"))):
                await query.message.reply_text("❌ Trade settings changed. Please review the order.")
                return "AWAIT_TOKEN"
            data["limit_sell_prepared"] = prepared
            sell_amount_text = token_balance_text({
                "raw_amount": amount_tokens, "decimals": decimals,
            })

        order_fingerprint = json.dumps(
            [
                uid, side, mint, entry_mcap, amount_usdc, amount_tokens,
                json.loads(json.dumps(data.get("tps", [{"pct": "Not Set", "token": "00%"}]))),
                str(data.get("sl", "Not Set")),
                str(data.get("sl_token_pct", "00%")),
            ],
            separators=(",", ":"),
            sort_keys=True,
        )
        if side == "sell":
            data["limit_order_request_id"] = request_id
        else:
            data["limit_order_request_id"] = request_id
        data["limit_order_fingerprint"] = order_fingerprint
        result = await create_limit_order(
            user_id=uid,
            side=side,
            token_mint=mint,
            token_symbol=symbol,
            entry_mcap=entry_mcap,
            amount_usdc=amount_usdc,
            amount_tokens=amount_tokens,
            tp_data=json.dumps(data.get("tps", [{"pct": "Not Set", "token": "00%"}])),
            sl_price=str(data.get("sl", "Not Set")),
            sl_token_pct=str(data.get("sl_token_pct", "00%")),
            request_id=request_id,
            wallet_address=prepared["wallet_address"] if side == "sell" else None,
            token_decimals=prepared["decimals"] if side == "sell" else None,
        )

        if not result.get("success"):
            if side == "sell":
                data.pop("limit_sell_prepared", None)
            await query.message.reply_text(
                f"❌ Order failed: {result.get('error', 'Unknown error')}"
            )
            return "AWAIT_TOKEN"

        if result.get("already_created"):
            text = "✅ This limit order was already created. Check Orders for its details."
        else:
            text = (
                f"✅ LIMIT {side.upper()} ORDER CREATED\n\n"
                f"Token: {symbol}\n"
                f"Entry Mcap: {data.get('entry_mcap') if side == 'buy' else f'{entry_mcap:,.2f}'}\n"
                + (
                    f"Buy Amount: ${amount_usdc}"
                    if side == "buy"
                    else (
                        f"Token Quantity: {sell_amount_text}"
                        if getattr(update.effective_chat, "type", None) == "private"
                        else "Token Quantity: Hidden in group chats"
                    )
                )
                + "\n\nOrder is now active and will be checked every 15 seconds."
            )
            if (any(tp.get("pct") != "Not Set" for tp in data.get("tps", []))
                    or data.get("sl", "Not Set") != "Not Set"):
                text += "\n\n⚠️ TP/SL settings are saved but are not executed by the limit engine."
        data["limit_view_closed"] = True
        await query.edit_message_text(text)

        return ConversationHandler.END

    except Exception:
        data.pop("limit_view_closed", None)
        logger.exception("Limit order creation error")
        await query.message.reply_text(
            "❌ Order creation could not be confirmed. Retry or check Orders before starting a new order."
        )
        return "AWAIT_TOKEN"
    finally:
        if data.get("limit_order_inflight") is guard:
            data.pop("limit_order_inflight", None)

async def toggle_side(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    cancel_limit_refresh(context)
    await query.answer()

    side = query.data.replace("side_", "")

    if side not in ("buy", "sell"):
        return await refresh_ui(update, context)

    previous_side = context.user_data.get("side", "buy")
    if side != previous_side:
        if previous_side == "sell" and not context.user_data.get("selected_amt"):
            context.user_data["sell_custom_selected"] = False
        context.user_data[f"{previous_side}_selected_amt"] = context.user_data.get(
            "selected_amt", "$5" if previous_side == "buy" else ""
        )
        context.user_data["selected_amt"] = context.user_data.get(
            f"{side}_selected_amt", "$5" if side == "buy" else ""
        )
        context.user_data.pop("sell_input_error", None)
    context.user_data["side"] = side
    return await refresh_ui(update, context)

async def toggle_mcap_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()

    current = context.user_data.get("toggle", "mcap")
    context.user_data["toggle"] = (
        "price" if current == "mcap" else "mcap"
    )

    return await refresh_ui(update, context)


async def show_chart(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()

    mint = context.user_data.get("mint")

    if not mint:
        await query.answer("❌ No token selected.", show_alert=True)
        return "AWAIT_TOKEN"

    chart_url = f"https://dexscreener.com/solana/{mint}"

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Open Live Chart", url=chart_url)],
        [InlineKeyboardButton("🔙 Back", callback_data="refresh_ui")]
    ])

    await query.edit_message_text(
        f"📊 **Token Chart**\n\n"
        f"Token: `{mint}`\n\n"
        f"Open the live chart below.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )

    return "AWAIT_TOKEN"
    
