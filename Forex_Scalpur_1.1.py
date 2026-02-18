import MetaTrader5 as mt5
import pandas as pd
import time

# Configuration Settings
CURRENCY_PAIR = "EURUSD"  # Currency pair to trade
TIMEFRAME = mt5.TIMEFRAME_M1  # 1-minute timeframe
LOT_SIZE = 0.1  # Position size
MAX_DAILY_LOSS = 100  # Maximum allowable daily loss in currency
MAX_OPEN_TRADES = 5  # Maximum concurrent trades

# Initialize MetaTrader 5 connection
if not mt5.initialize():
    print("Failed to initialize MetaTrader5")
    quit()

# Initialize performance tracking
daily_loss = 0
open_trades = 0

# Helper functions
def get_price_data(symbol, timeframe, num_bars=100):
    """
    Fetch historical price data for a symbol and timeframe.
    """
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, num_bars)
    if rates is None:
        return None
    return pd.DataFrame(rates)

def calculate_indicators(price_data):
    """
    Calculate EMA, RSI, and Bollinger Bands.
    """
    price_data["EMA"] = price_data["close"].ewm(span=20).mean()  # 20-period EMA
    price_data["RSI"] = (100 - 100 / (1 + (price_data["close"].diff().clip(lower=0).rolling(window=14).mean()
                                           / abs(price_data["close"].diff()).rolling(window=14).mean())))
    price_data["UpperBand"] = price_data["close"].rolling(window=20).mean() + 2 * price_data["close"].rolling(window=20).std()
    price_data["LowerBand"] = price_data["close"].rolling(window=20).mean() - 2 * price_data["close"].rolling(window=20).std()
    return price_data.iloc[-1]  # Return the most recent row of calculated indicators

def check_trade_conditions(price_data):
    """
    Define trading logic.
    """
    ema = price_data["EMA"]
    rsi = price_data["RSI"]
    last_price = price_data["close"]

    # Buy condition: Price above EMA, RSI < 70
    if last_price > ema and rsi < 70:
        return "BUY"

    # Sell condition: Price below EMA, RSI > 30
    elif last_price < ema and rsi > 30:
        return "SELL"

    return None  # No trade signal

def place_trade(symbol, direction):
    """
    Place a buy or sell order with dynamically calculated stop-loss and take-profit.
    """
    global open_trades
    if open_trades < MAX_OPEN_TRADES:
        point = mt5.symbol_info(symbol).point
        price = mt5.symbol_info_tick(symbol).ask if direction == "BUY" else mt5.symbol_info_tick(symbol).bid

        # Dynamically calculate stop-loss and take-profit using live price data and minimum stop level
        symbol_info = mt5.symbol_info(symbol)
        if not symbol_info:  # Safety check
            print(f"Symbol info not available for {symbol}")
            return None

        # Use minimum stop distance if provided
        min_stop_distance = symbol_info.trade_stops_level * point
        if min_stop_distance == 0:  # Fallback if trade_stops_level is unavailable
            min_stop_distance = 10 * point  # Default to 10 points

        # Log values for debugging
        print(f"Symbol: {symbol}")
        print(f"Point size: {point}")
        print(f"Minimum stop distance: {min_stop_distance}")

        stop_loss = price - min_stop_distance if direction == "BUY" else price + min_stop_distance
        take_profit = price + min_stop_distance if direction == "BUY" else price - min_stop_distance

        # Log calculated values
        print(f"Direction: {direction}")
        print(f"Price: {price}")
        print(f"Stop Loss: {stop_loss}")
        print(f"Take Profit: {take_profit}")

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": LOT_SIZE,
            "type": mt5.ORDER_TYPE_BUY if direction == "BUY" else mt5.ORDER_TYPE_SELL,
            "price": price,
            "sl": stop_loss,
            "tp": take_profit,
            "deviation": 10,
            "magic": 234000,  # Unique identifier for this bot
            "comment": "Scalping bot",
        }

        result = mt5.order_send(request)
        if result.retcode == mt5.TRADE_RETCODE_DONE:
            open_trades += 1
            print(f"{direction} order placed successfully.")
            return result.order
        else:
            print(f"Order placement failed. Error: {result.comment} (Code: {result.retcode})")
    return None

def close_trade(order):
    """
    Close an open trade.
    """
    global open_trades
    position = mt5.positions_get(ticket=order)
    if position:
        close_request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": position[0].symbol,
            "volume": position[0].volume,
            "type": mt5.ORDER_TYPE_SELL if position[0].type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY,
            "price": mt5.symbol_info_tick(position[0].symbol).bid if position[0].type == mt5.ORDER_TYPE_BUY else mt5.symbol_info_tick(position[0].symbol).ask,
            "deviation": 10,
        }
        result = mt5.order_send(close_request)
        if result.retcode == mt5.TRADE_RETCODE_DONE:
            open_trades -= 1
            print("Trade closed successfully.")
        else:
            print(f"Failed to close trade. Error: {result.comment}")

# Main trading loop
def trading_loop():
    global daily_loss

    while daily_loss < MAX_DAILY_LOSS:
        # Fetch price data
        price_data = get_price_data(CURRENCY_PAIR, TIMEFRAME)
        if price_data is None or price_data.empty:
            continue

        # Calculate indicators and check trade conditions
        indicators = calculate_indicators(price_data)
        trade_signal = check_trade_conditions(indicators)

        # Place trades based on signal
        if trade_signal == "BUY":
            place_trade(CURRENCY_PAIR, "BUY")
        elif trade_signal == "SELL":
            place_trade(CURRENCY_PAIR, "SELL")

        # Monitor open trades
        for position in mt5.positions_get():
            profit = position.profit
            daily_loss += max(0, -profit)
            if daily_loss >= MAX_DAILY_LOSS:
                print("Max daily loss reached. Halting trading.")
                return

        time.sleep(10)  # Pause before checking again

# Start bot
if __name__ == "__main__":
    try:
        trading_loop()
    finally:
        mt5.shutdown()
