import ccxt
import numpy as np
import pandas as pd
import time
import threading
import logging
from logging.handlers import TimedRotatingFileHandler
import time
from datetime import datetime, timedelta
from tensorflow import keras
from tensorflow.keras import layers
import tkinter as tk
from tkinter import scrolledtext, messagebox
import sys
import io
import queue
import socket
import pdb 
import websocket
import json

# Enforce IPv4 for all socket connections
def force_ipv4(hostname, *args, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (socket.gethostbyname(hostname), 443))]

socket.getaddrinfo = force_ipv4

# Function to check for improper values

def run_background_tasks():
    # Initialize and start background threads
    thread = threading.Thread(target=trade)
    thread.daemon = True
    thread.start()



def check_for_improper_values(value, name):
    if isinstance(value, (np.ndarray, list)):
        flattened = np.array(value).flatten()
        if flattened.size != 1:
            app_logger.error(f"[IMPROPER VALUE] {name} is not scalar. Shape: {flattened.shape}, Value: {value}")
            return True
    elif not isinstance(value, (int, float)):
        app_logger.error(f"[IMPROPER VALUE] {name} is of unexpected type {type(value)}. Value: {value}")
        return True
    return False
    
# Logging Setup
def setup_logging():
    # Logger for general application events
    app_logger = logging.getLogger("CryptoBotAppLogger")
    app_logger.setLevel(logging.INFO)
    app_handler = TimedRotatingFileHandler("hft_app.log", when="midnight", interval=1, backupCount=7)
    app_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
    app_logger.addHandler(app_handler)

    # Logger for transactions
    transaction_logger = logging.getLogger("CryptoBotTransactionLogger")
    transaction_logger.setLevel(logging.INFO)
    transaction_handler = TimedRotatingFileHandler("hft_transactions.log", when="midnight", interval=1, backupCount=7)
    transaction_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - TRANSACTION DATA: %(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
    transaction_logger.addHandler(transaction_handler)

    return app_logger, transaction_logger

app_logger, transaction_logger = setup_logging()

# Example of how to use the loggers
def log_example():
    app_logger.info("This is a general application event.")
    transaction_logger.info("Transaction executed: Buy 100 BTC at $9000")

# Call this function to perform logging in your application or during transactions
log_example()

# Global Variables
SIMULATION_MODE = False
exchange = None
symbol = 'XRP/USDT'
timeframe = '1m'
PAPER_TRADING = False
virtual_balance = 10000.0  # Virtual account balance
virtual_holdings = 0.0  # Virtual cryptocurrency holdings
input_length = 30
model = None
buy_multiplier = None
sell_multiplier = None

# Create a queue for logging
log_queue = queue.Queue()





# RedirectText Class
class RedirectText(io.StringIO):
    def __init__(self, widget, queue):
        super().__init__()
        self.widget = widget
        self.queue = queue

    def write(self, text):
        self.queue.put(text)

    def flush(self):
        pass

def setup_trade_parameters():
    global buy_multiplier
    global sell_multiplier
    buy_multiplier = float(buy_multiplier_var.get()) 
    sell_multiplier = float(sell_multiplier_var.get())

# Function to periodically check the log queue and update the log_text widget
def process_log_queue():
    while not log_queue.empty():
        text = log_queue.get_nowait()
        log_text.configure(state='normal')
        log_text.insert(tk.END, text)
        log_text.configure(state='disabled')
        log_text.see(tk.END)
    root.after(100, process_log_queue)  # Schedule the next log processing



# Model Definition (Simple LSTM for Micro Price Movement)
def build_model(input_length=input_length):
    model = keras.Sequential([
        keras.Input(shape=(input_length, 1)),  # Specify the input shape using an Input layer
        layers.LSTM(50, return_sequences=True),
        layers.LSTM(25),
        layers.Dense(1)
    ])
    model.compile(optimizer='adam', loss='mse')
    return model


def initialize_model():
    global model
    input_length = 30  # Ensure this value is appropriate for your model's input layer
    model = build_model(input_length)

# Make sure to call initialize_model() at the start of your main GUI function or before starting threads
initialize_model()



def update_model():
    global model, input_shape_var
    try:
        input_length = int(input_shape_var.get())  # Get the new input length from the GUI
    except ValueError: 
        log_queue.put("Invalid input for model window size. Using default./n")
        input_length = default_input_length

    
    
    log_queue.put("Model updated with new input shape.\n")
    model = build_model()

# Function to clear the trained model
def clear_model():
    global model
    model = build_model()
    log_queue.put("Model cleared and reinitialized.\n")
    
def delete_saved_model():
    import os
    try:
        os.remove('hft_model_checkpoint.keras')
        log_queue.put("Saved model file deleted successfully.\n")
    except FileNotFoundError:
        log_queue.put("No saved model file found to delete.\n")
    except Exception as e:
        log_queue.put(f"Error deleting saved model file: {e}\n")

# Data Collection with Error Handling
def fetch_data():
    if exchange is None:
        log_queue.put("Error: Exchange is not initialized.\n")
        return []

    try:
        if 'alpaca' in exchange.id:
            ohlcv = exchange.fetch_ohlcv(symbol, timeframe, params={'crypto': True})
        else:
            ohlcv = exchange.fetch_ohlcv(symbol, timeframe, limit=31)
            app_logger.info(f"Time of fetch")

        df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        app_logger.info(f"Fetched OHLCV data: {df.head()}")
        close_prices = df['close'].astype(float).values.flatten()
        app_logger.info(f"Fetched prices shape: {close_prices.shape}")
        return close_prices
    except Exception as e:
        app_logger.error(f"Error fetching data: {e}")
        log_queue.put(f"Error fetching data: {e}\n")
        return np.array([])  # Return empty array for safety


# Preprocessing (Sliding Window)
def preprocess(data):
    data = np.array(data).reshape(-1, 1).astype(float)
    normalized_data = (data - np.min(data)) / (np.max(data) - np.min(data))
    x, y = [], []
    #for i in range(len(normalized_data + 1)):
    for i in range(len(normalized_data) - input_length):    
        x.append(normalized_data[i:i+input_length])
        y.append(normalized_data[i+input_length])
    x_array, y_array = np.array(x), np.array(y).flatten()
    app_logger.info(f"Preprocessed data shape: x={x_array.shape}, y={y_array.shape}")
    return x_array, y_array

# Simulated Buy/Sell Orders
def simulated_order(order_type, amount):
    global virtual_balance, virtual_holdings  # Declare these variables as global
    try:
        prices = fetch_data()
        
        # Log the type and size of prices to ensure correct data handling
        transaction_logger.info(f"Fetched prices with type: {type(prices)}, size: {prices.size}")
        
        if prices is None:
            log_queue.put("[SIMULATION] Error fetching live data. No data returned.\n")
            app_logger.error("No data returned from fetch_data() - prices is None")
            return False
        elif prices.size == 0:
            log_queue.put("[SIMULATION] Error fetching live data. Empty dataset.\n")
            app_logger.error("Empty dataset returned from fetch_data() - prices.size is 0")
            return False

        # Ensure current_price is a scalar and log it
        current_price = ensure_scalar(prices[-1])
        transaction_logger.info(f"Current price after scalar conversion: {current_price}, type={type(current_price)}")

        if order_type == 'buy':
            cost = amount * current_price
            transaction_logger.info(f"Attempting BUY: Amount={amount}, Cost={cost}, Current Balance={virtual_balance}")

            if virtual_balance >= cost:
                virtual_balance -= cost
                virtual_holdings += amount
                
                transaction_logger.info(f"BUY successful: New balance={virtual_balance}, New holdings={virtual_holdings}")
                return True
            else:
                transaction_logger.warning(f"BUY failed: Insufficient balance. Needed={cost}, Available={virtual_balance}")
                return False

        elif order_type == 'sell':
            transaction_logger.info(f"Attempting SELL: Amount={amount}, Current holdings={virtual_holdings}")

            if virtual_holdings >= amount:
                revenue = amount * current_price
                virtual_balance += revenue
                virtual_holdings -= amount
               
                transaction_logger.info(f"SELL successful: New balance={virtual_balance}, Remaining holdings={virtual_holdings}")
                return True
            else:
                transaction_logger.warning(f"SELL failed: Insufficient holdings. Needed={amount}, Available={virtual_holdings}")
                return False

    except Exception as e:
        app_logger.error(f"Exception in simulated_order: {e}")
        log_queue.put(f"[SIMULATION] Exception in simulated_order: {e}\n")
        return False







# Live Trading Orders
def live_order(order_type, amount):
    try:
        if order_type == 'buy':
            exchange.create_market_buy_order(symbol, amount)
            log_queue.put(f"[LIVE] BUY: {amount} {symbol} placed successfully.\n")
            transaction_logger.info(f"[LIVE] BUY: {amount} {symbol} placed successfully.")
        elif order_type == 'sell':
            exchange.create_market_sell_order(symbol, amount)
            log_queue.put(f"[LIVE] SELL: {amount} {symbol} placed successfully.\n")
            transaction_logger.info(f"[LIVE] SELL: {amount} {symbol} placed successfully.")
    except Exception as e:
        log_queue.put(f"[LIVE] Error placing {order_type.upper()} order: {e}\n")
        transaction_logger.error(f"[LIVE] Error placing {order_type.upper()} order: {e}")
        app_logger.error(f"[LIVE] Error placing {order_type.upper()} order: {e}")
# Trading Logic (Buy/Sell Signals) with Debugging
# Helper functions for scalar comparisons
def ensure_scalar(value):
    """
    Ensure the value is a scalar. Convert arrays to scalars and handle NumPy float types.
    """
    
    if isinstance(value, (np.ndarray, list)):
        flattened = np.array(value).flatten()
        if flattened.size != 1:
            raise ValueError(f"Expected a scalar, but got an array of shape {flattened.shape}")
        return float(flattened[0])
    elif isinstance(value, (np.floating, np.integer)):  # Handle NumPy types
        return float(value)
    return float(value) if isinstance(value, (int, float)) else value
 
def is_greater_than(a, b):
    """Safely compare if a scalar is greater than b."""
    return float(a) > float(b)

def is_less_than(a, b):
    """Safely compare if a scalar is less than b."""
    return float(a) < float(b)

def safe_compare_greater(a, b):
    """Compare if scalar a is greater than b, safely handling unexpected array input."""
    return float(a) > float(b)

def safe_compare_less(a, b):
    """Compare if scalar a is less than b, safely handling unexpected array input."""
    return float(a) < float(b)

def fetch_balance_safely():
    try:
        balance = exchange.fetch_balance()
        free_usdt = float(balance['free'].get('USDT'))
        free_xrp = float(balance['free'].get('XRP'))
        transaction_logger.info(f"Balance fetched. Free USDT: {free_usdt}, Free XRP: {free_xrp}")
        return free_usdt, free_xrp
    except Exception as e:
        app_logger.error(f"Error fetching balance: {e}")
        log_queue.put(f"Error fetching balance: {e}\n")
        return 0, 0 
# Trading Logic (Buy/Sell Signals) with Debugging
# Trading Logic (Buy/Sell Signals) with Debugging
def trade():
    
    global buy_multiplier
    if buy_multiplier is None:
        setup_trade_parameters()

    while True:
        global model #Ensure model is declared global if its not being passed 
        try:
            free_usdt, free_xrp = fetch_balance_safely()  # Fetch balances
                         # Your trading logic here using free_usdt and model
            prices = fetch_data()
            if len(prices) > input_length:
                x, _ = preprocess(prices)

                # Debugging predictions
                app_logger.info(f"Last window for prediction: x[-1] shape={x[-1].shape}")
                prediction_output = model.predict(x[-1].reshape(1, input_length, 1))
                app_logger.info(f"Model prediction raw output: {prediction_output}")
                app_logger.info(f"Model prediction shape: {prediction_output.shape}")

                # Ensure scalar comparisons
                normalized_last_price = ensure_scalar((prices[-1] - np.min(prices)) / (np.max(prices) - np.min(prices)))
                prediction = ensure_scalar(prediction_output[0][0])

                # Debugging values
                app_logger.info(f"Prediction (scalar): {prediction}, Normalized Last Price (scalar): {normalized_last_price}")

                # Perform comparisons
                #buy_condition = prediction >= normalized_last_price * buy_multiplier
                #sell_condition = prediction <= normalized_last_price * sell_multiplier
                if normalized_last_price >= 0.9:
                    buy_condition = False
                    sell_condition = prediction <= normalized_last_price
                
                elif normalized_last_price <= 0.24:
                    buy_condition = prediction >= normalized_last_price
                    sell_condition = False    
                
                else:                



                
                    buy_condition = prediction >= normalized_last_price * buy_multiplier
                    sell_condition = prediction <= normalized_last_price * sell_multiplier


                app_logger.info(f"Comparison Result (buy): {buy_condition}, Type: {type(buy_condition)}")
                app_logger.info(f"Comparison Result (sell): {sell_condition}, Type: {type(sell_condition)}")

                if SIMULATION_MODE:
                    if buy_condition:
                        simulated_order('buy', 1000)
                    elif sell_condition:
                        simulated_order('sell', 1000)
                else:
                    try:
                        balance = exchange.fetch_balance_safely()
                        free_usdt, free_xrp = fetch_balance_safely()

                        app_logger.info(f"Free USDT: {free_usdt}, Free XRP: {free_xrp}")

                        if buy_condition and free_usdt > 10:
                            live_order('buy', 0.01)
                        elif sell_condition and free_xrp > 0.01:
                            live_order('sell', 0.01)
                    except Exception as e:
                        log_queue.put(f"Error in fetching balance or placing live order: {e}\n")
                        app_logger.error(f"Error in fetching balance or placing live order: {e}")
        except Exception as e:
            log_queue.put(f"Error in trading logic: {e}\n")
            app_logger.error(f"Error in trading logic: {e}")
            app_logger.info(f"Free USDT Type: {type(free_usdt)}, Free XRP Type: {type(free_xrp)}")
                            
        time.sleep(1)  # Ensure rate limit compliance



# Multithreading for Simultaneous Training and Trading with Exception Handling
def run_threads():
    def train_thread():
        try:
            train_model()
        except Exception as e:
            log_queue.put(f"Error in training thread: {e}\n")
    
    def trade_thread():
        try:
            trade()
        except Exception as e:
            log_queue.put(f"Error in trading thread: {e}\n")

    threading.Thread(target=train_thread, daemon=True).start()
   
    threading.Thread(target=trade_thread, daemon=True).start()
    
# Training Loop (Continuous Learning) with Checkpointing
def train_model():
    while True:
        prices = fetch_data()
        if len(prices) > 30:
            x, y = preprocess(prices)
            model.fit(x, y, epochs=3, batch_size=32, verbose=0)
            model.save('hft_model_checkpoint.keras')  # Save model periodically
            log_queue.put("Model trained and saved.\n")
        time.sleep(60)  # Update model every minute

# GUI Application Class
def clear_log():
    import os
    try:
        os.remove('hft_bot.log')
        log_queue.put("Log file cleared successfully.\n")
    except FileNotFoundError:
        log_queue.put("No log file found to clear.\n")
    except Exception as e:
        log_queue.put(f"Error clearing log file: {e}\n")
        


def gui_app():
    global root, log_text
    global buy_multiplier_var
    global sell_multiplier_var
    global input_shape_var

    root = tk.Tk()
    root.title("Crypto HFT Bot Configuration")

    def submit():
        
        global exchange, SIMULATION_MODE, PAPER_TRADING, buy_multiplier_var
        api_key = api_key_entry.get()
        secret_key = secret_key_entry.get()
        exchange_type = exchange_var.get().lower()
        rate_limit = rate_limit_var.get().lower()
        simulation = simulation_var.get().lower()
        
        SIMULATION_MODE = simulation == 'yes'

        try:
            if exchange_type == 'alpaca':
                api_url = 'https://paper-api.alpaca.markets/v2' if PAPER_TRADING else 'https://api.alpaca.markets/v2'
                exchange = ccxt.alpaca({
                    'apiKey': api_key,
                    'secret': secret_key,
                    'enableRateLimit': rate_limit == 'yes',
                    'urls': {'api': {'public': api_url, 'private': api_url}}
                })
            elif exchange_type == 'binance':
                exchange = ccxt.binance({
                    'apiKey': api_key,
                    'secret': secret_key,
                    'enableRateLimit': rate_limit == 'yes'
                })
            elif exchange_type == 'binanceus':
                exchange = ccxt.binanceus({
                    'apiKey': api_key,
                    'secret': secret_key,
                    'enableRateLimit': 'yes'
                })
            else:
                log_queue.put("Error: Unsupported exchange type.\n")
                return

            # Synchronize time difference with the server
            exchange.load_time_difference()
            log_queue.put("Time difference synchronized with the server.\n")

            # Test exchange initialization
            balance = exchange.fetch_balance()
            log_queue.put("Exchange initialized successfully.\n")
        except Exception as e:
            log_queue.put(f"Error initializing exchange: {e}\n")
            exchange = None
            return

        action = action_var.get()
        if action == 'backtest':
            backtest_bot()
        else:
           
            run_threads()

    def stop_bot():
        messagebox.showinfo("Stop", "Stopping the bot is not yet implemented.")

    def force_buy():
        try:
            amount = float(force_amount_entry.get())
            if amount <= 0:
                raise ValueError("Amount must be positive.")
            if SIMULATION_MODE:
                simulated_order('buy', amount)
            else:
                live_order('buy', amount)
            update_balance_display()
        except ValueError as e:
            log_queue.put(f"[SIMULATION] Error: {str(e)}\n")
            messagebox.showerror("Error", f"Invalid amount entered for Force Buy: {e}")

    def force_sell():
        try:
            amount = float(force_amount_entry.get())
            if amount <= 0:
                raise ValueError("Amount must be positive.")
            if SIMULATION_MODE:
                simulated_order('sell', amount)
            else:
                live_order('sell', amount)
            update_balance_display()
        except ValueError as e:
            log_queue.put(f"[SIMULATION] Error: {str(e)}\n")
            messagebox.showerror("Error", f"Invalid amount entered for Force Sell: {e}")

    def update_balance_display():
        balance_var.set(f"Balance: ${virtual_balance:.2f}, Holdings: {virtual_holdings:.6f} XRP")
        
    def clear_training_save():
        clear_model()
        delete_saved_model()
    
    def clear_log_file():
        clear_log()
    
    
    

    input_frame = tk.Frame(root)
    input_frame.pack(side=tk.LEFT, padx=10, pady=10)

    # Create variables
    input_shape_var = tk.StringVar(value="30")
    buy_multiplier_var = tk.StringVar(value="1.009")
    sell_multiplier_var = tk.StringVar(value="0.958")
    balance_var = tk.StringVar(value=f"Balance: ${virtual_balance:.2f}, Holdings: {virtual_holdings:.6f} XRP")
    buy_multiplier = float(buy_multiplier_var.get())
    sell_multiplier = float(sell_multiplier_var.get())

    input_frame = tk.Frame(root)
    input_frame.pack(side=tk.LEFT, padx=10, pady=10)

    # API Key
    tk.Label(input_frame, text="API Key:").grid(row=0, column=0)
    api_key_entry = tk.Entry(input_frame)
    api_key_entry.grid(row=0, column=1)

    # Secret Key
    tk.Label(input_frame, text="Secret Key:").grid(row=1, column=0)
    secret_key_entry = tk.Entry(input_frame)
    secret_key_entry.grid(row=1, column=1)

    # Exchange
    tk.Label(input_frame, text="Exchange:").grid(row=2, column=0)
    exchange_var = tk.StringVar(value="binance")
    exchange_entry = tk.Entry(input_frame, textvariable=exchange_var)
    exchange_entry.grid(row=2, column=1)

    # Rate Limit
    tk.Label(input_frame, text="Enable Rate Limit (yes/no):").grid(row=3, column=0)
    rate_limit_var = tk.StringVar(value="yes")
    rate_limit_entry = tk.Entry(input_frame, textvariable=rate_limit_var)
    rate_limit_entry.grid(row=3, column=1)

    # Simulation Mode
    tk.Label(input_frame, text="Simulation Mode (yes/no):").grid(row=4, column=0)
    simulation_var = tk.StringVar(value="yes")
    simulation_entry = tk.Entry(input_frame, textvariable=simulation_var)
    simulation_entry.grid(row=4, column=1)

    # Action
    tk.Label(input_frame, text="Action (backtest/start):").grid(row=5, column=0)
    action_var = tk.StringVar(value="start")
    action_entry = tk.Entry(input_frame, textvariable=action_var)
    action_entry.grid(row=5, column=1)

    # Force Trade Amount
    tk.Label(input_frame, text="Force Trade Amount:").grid(row=6, column=0)
    force_amount_entry = tk.Entry(input_frame)
    force_amount_entry.grid(row=6, column=1)

    # Buttons
    tk.Button(input_frame, text="Submit", command=submit).grid(row=7, column=0)
    tk.Button(input_frame, text="Stop", command=stop_bot).grid(row=7, column=1)
    tk.Button(input_frame, text="Force Buy", command=force_buy).grid(row=8, column=0)
    tk.Button(input_frame, text="Force Sell", command=force_sell).grid(row=8, column=1)
    tk.Button(input_frame, text="Clear Training Save", command=clear_training_save).grid(row=9, column=0, columnspan=2)
    tk.Button(input_frame, text="Clear Log File", command=clear_log_file).grid(row=10, column=0, columnspan=2)

    # Balance Display
    tk.Label(input_frame, text="Balance and Holdings:").grid(row=11, column=0)
    tk.Label(input_frame, textvariable=balance_var).grid(row=11, column=1)

    # Input Shape
    tk.Label(input_frame, text="Input Shape (window size):").grid(row=12, column=0)
    input_shape_entry = tk.Entry(input_frame, textvariable=input_shape_var)
    input_shape_entry.grid(row=12, column=1)

    # Multipliers
    tk.Label(input_frame, text="Buy Multiplier:").grid(row=13, column=0)
    buy_multiplier_entry = tk.Entry(input_frame, textvariable=buy_multiplier_var)
    buy_multiplier_entry.grid(row=13, column=1)

    tk.Label(input_frame, text="Sell Multiplier:").grid(row=14, column=0)
    sell_multiplier_entry = tk.Entry(input_frame, textvariable=sell_multiplier_var)
    sell_multiplier_entry.grid(row=14, column=1)

    tk.Button(input_frame, text="Update Settings", command=update_model).grid(row=15, column=0, columnspan=2)

    # Log Text
    log_frame = tk.Frame(root)
    log_frame.pack(side=tk.RIGHT, padx=10, pady=10)
    log_text = scrolledtext.ScrolledText(log_frame, state='disabled', width=50, height=20)
    log_text.pack()

    root.after(100, process_log_queue)
    root.mainloop()

def setup_entry(frame, row, label_text, variable=None):
    """Helper function to create labeled entries."""
    tk.Label(frame, text=label_text).grid(row=row, column=0)
    entry = tk.Entry(frame, textvariable=variable if variable else tk.StringVar())
    entry.grid(row=row, column=1)
    return entry

if __name__ == "__main__":
    gui_app()
