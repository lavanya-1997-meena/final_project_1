
import streamlit as st
import pandas as pd
import pymysql
import re
import os
import bcrypt
from sqlalchemy import create_engine, text
from urllib.parse import quote_plus
import plotly.express as px
from dotenv import load_dotenv

load_dotenv(
    dotenv_path=r"F:\lavanya\Axis bank project-1\.env",
    override=True
)

from rag import ask_llm, ask_management_rag


# Page configuration
st.set_page_config(
    page_title="Axis Bank AI Assistant",
    page_icon="🏦",
    layout="wide"
)

# Main heading
st.markdown("""

<div style="     background-color: #E3F2FD;
                 padding: 25px;     
                 border-radius: 15px;     
                 text-align: center;     
                 border: 1px solid #90CAF9;     
                 max-width: 750px;     
                 margin: auto; ">

<h1 style="color: #1565C0; margin-bottom: 10px;">
    🏦 Axis Bank AI Assistant
</h1>

<h2 style="color: #1976D2; margin-top: 5px;">
    Welcome to Intelligent Banking
</h2>

<p style="
    color: #455A64;
    font-size: 18px;
    margin-bottom: 5px;
">
    Your personal financial assistant for banking
    insights and financial analysis.
</p>

</div>
""", unsafe_allow_html=True)

st.divider()
# database connection
def get_connection():

    

    DB_USER = os.getenv("DB_USER")
    DB_PASSWORD = quote_plus(os.getenv("DB_PASSWORD", ""))
    DB_HOST = os.getenv("DB_HOST")
    DB_PORT = os.getenv("DB_PORT", "3306")
    DB_NAME = os.getenv("DB_NAME")

    if not DB_HOST or DB_HOST == "your-rds-endpoint":
        raise ValueError("Invalid RDS endpoint. Check your .env file")

    DB_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    

    engine = create_engine(
        DB_URL,
        pool_pre_ping=True
    )

    return engine

# Read Database
def read_data(query, params=None):

    engine = get_connection()

    with engine.connect() as conn:

        df = pd.read_sql(
            text(query),
            conn,
            params=params or {}
        )

    return df

# Create Password with bytes

def hash_password(password):

    return bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")

# Password verification

def verify_password(password, hashed_password):

    return bcrypt.checkpw(
        password.encode("utf-8"),
        hashed_password.encode("utf-8")
    )




def create_users_table():

    engine = get_connection()

    with engine.begin() as conn:

        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS users (

                user_id INT AUTO_INCREMENT PRIMARY KEY,

                customer_id VARCHAR(30) UNIQUE,

                username VARCHAR(50) UNIQUE NOT NULL,

                password_hash VARCHAR(255) NOT NULL,

                role ENUM('customer', 'manager') NOT NULL,

                is_active BOOLEAN DEFAULT TRUE,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))

# Check valid customer ID
def valid_customer_id(customer_id):

    pattern = r"^CIF[0-9]{8}$"

    return re.fullmatch(pattern, customer_id) is not None

# Check customer ID in RDS Database
def customer_exists(customer_id):

    df = read_data(
        """
        SELECT customer_id
        FROM customers
        WHERE customer_id = :cid
        LIMIT 1
        """,
        {"cid": customer_id}
    )

    return not df.empty


def user_exists(customer_id):

    df = read_data(
        """
        SELECT user_id
        FROM users
        WHERE customer_id = :cid
        """,
        {"cid": customer_id}
    )

    return not df.empty

# New Regiter(customer) in Axis bank portal

def register_customer(customer_id, username, password):

    # Step 1: Check Customer ID format
    if not valid_customer_id(customer_id):
        return False, "Invalid Customer ID format"

    # Step 2: Connect to RDS
    engine = get_connection()

    # Step 3: Check Customer ID in customers table(RDS)
    if not customer_exists(customer_id):
        return False, "Customer ID not found in Bank records"

    # Step 4: Check already registered
    if user_exists(customer_id):
        return False, "Already Registered"

    # Step 5: Hash password
    hashed = hash_password(password)

    try:

        # Step 6: Insert new user
        with engine.begin() as conn:

            conn.execute(
                text("""
                    INSERT INTO users
                    (customer_id, username, password_hash, role)
                    VALUES
                    (:cid, :username, :password, 'customer')
                """),
                {
                    "cid": customer_id,
                    "username": username,
                    "password": hashed
                }
            )

        # Step 7: Success
        return True, "Registration Successful!"

    except Exception:
        return False, "Username already exists or database error"

def register_manager(username, password):

    if not username:
        return False, "Please enter username"
    if len(password) < 8:
        return False, "Password must contain at least 8 characters"
    hashed = hash_password(password)
    engine = get_connection()

    try:
        with engine.begin() as conn:

            conn.execute(
                text("""
                    INSERT INTO users
                    (customer_id, username, password_hash, role)
                    VALUES
                    (NULL, :username, :password, 'manager')
                """),
                {
                    "username": username,
                    "password": hashed
                }
            )

        return True, "Manager Registration Successful!"

    except Exception as error:
        return False, "Username already exists or database error"

def verify_login(username, password):

    df = read_data(
        """
        SELECT
            user_id,
            customer_id,
            username,
            password_hash,
            role,
            is_active
        FROM users
        WHERE username = :username
        LIMIT 1
        """,
        {"username": username}
    )

    if df.empty:
        return None

    user = df.iloc[0]

    if not user["is_active"]:
        return None

    if verify_password(
        password,
        user["password_hash"]
    ):

        return {
            "user_id": int(user["user_id"]),
            "customer_id": user["customer_id"],
            "username": user["username"],
            "role": user["role"]
        }

    return None

# INITIALIZE DATABASE TABLE

try:
    create_users_table()

except Exception as error:
    st.error("Database connection failed. Check your RDS settings.")
    st.stop()

# CUSTOMER DATA FUNCTION

def get_customer_details(customer_id):

    return read_data(
        """
        SELECT *
        FROM customers
        WHERE customer_id = :cid
        """,
        {"cid": customer_id}
    )


def get_customer_accounts(customer_id):

    return read_data(
        """
        SELECT *
        FROM accounts
        WHERE customer_id = :cid
        """,
        {"cid": customer_id}
    )


def get_customer_transactions(customer_id):

    return read_data(
        """
        SELECT *
        FROM transactions
        WHERE customer_id = :cid
        ORDER BY date DESC
        """,
        {"cid": customer_id}
    )

def get_customer_features(customer_id):

    return read_data(
        """
        SELECT *
        FROM features
        WHERE customer_id = :cid
        """,
        {"cid": customer_id}
    )

# User(customer) ask question to Ask AI assitant

def user_ai_assistant(customer_id):

    st.divider()

    st.subheader("🤖 Axis Bank AI Assistant")

    question = st.chat_input(
        "Ask your banking question..."
    )

    if question:

        with st.chat_message("user"):
            st.write(question)

        with st.chat_message("assistant"):

            with st.spinner("AI is thinking..."):

                answer = ask_llm(
                    question,
                    customer_id
                )

                st.write(answer)


# Management AI assistant
def management_ai_assistant():

    st.divider()

    st.subheader("🤖 Management AI Assistant")

    question = st.chat_input(
        "Ask management banking questions..."
    )

    if question:

        with st.chat_message("user"):
            st.write(question)

        with st.chat_message("assistant"):

            with st.spinner("AI is thinking..."):

                answer = ask_management_rag(question)

                st.write(answer)


# Customer Dashboard
def show_customer_dashboard(customer_id):

    st.title("🏦 My Banking Dashboard")

    # Fetch logged-in customer's data

    customer = get_customer_details(customer_id)

    accounts = get_customer_accounts(customer_id)

    transactions = get_customer_transactions(customer_id)

    features = get_customer_features(customer_id)

    # Check customer
    if customer.empty:

        st.error("Customer details not found")

        return

    # Customer name

    customer_row = customer.iloc[0]

    if "customer_name" in customer.columns:

        customer_name = customer_row["customer_name"]

    elif "account_holder" in customer.columns:

        customer_name = customer_row["account_holder"]

    else:

        customer_name = customer_id

    st.subheader(f"Welcome, {customer_name}!")

    st.caption(f"Customer ID: {customer_id}")

    st.divider()

    # Convert account columns to numeric 

    for col in [
        "opening_balance",
        "closing_balance",
        "total_credits",
        "total_debits"
    ]:

        if col in accounts.columns:

            accounts[col] = pd.to_numeric(
                accounts[col],
                errors="coerce"
            ).fillna(0)

    # Account metrics

    opening = (
        accounts["opening_balance"].sum()
        if "opening_balance" in accounts.columns else 0
    )

    closing = (
        accounts["closing_balance"].sum()
        if "closing_balance" in accounts.columns else 0
    )

    credits = (
        accounts["total_credits"].sum()
        if "total_credits" in accounts.columns else 0
    )

    debits = (
        accounts["total_debits"].sum()
        if "total_debits" in accounts.columns else 0
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Opening Balance",
        f"₹{opening:,.2f}"
    )

    col2.metric(
        "Closing Balance",
        f"₹{closing:,.2f}"
    )

    col3.metric(
        "Total Credits",
        f"₹{credits:,.2f}"
    )

    col4.metric(
        "Total Debits",
        f"₹{debits:,.2f}"
    )

    st.divider()

    # Customer financial features
    st.subheader("📊 My Financial Features")

    if not features.empty:
        data=features[['feature_name','feature_value']]

        st.dataframe(
            data,
            use_container_width=True,
            hide_index=True
        )

    else:

        st.info("No feature records available")

    st.divider()

    # Transactions

    st.subheader("My Transactions")

    if not transactions.empty:

        for col in ["debit", "credit"]:

            if col in transactions.columns:

                transactions[col] = pd.to_numeric(
                    transactions[col],
                    errors="coerce"
                ).fillna(0)

        st.dataframe(
            transactions,
            use_container_width=True,
            hide_index=True
        )

        # Expense chart

        if (
            "category" in transactions.columns
            and "debit" in transactions.columns
        ):

            expense_data = (
                transactions.groupby("category")["debit"]
                .sum()
                .reset_index()
            )

            expense_data = expense_data[
                expense_data["debit"] > 0
            ]

            if not expense_data.empty:

                st.subheader("My Expense Analysis")

                fig = px.pie(
                    expense_data,
                    names="category",
                    values="debit",
                    title="Expense by Category"
                )

                st.plotly_chart(
                    fig,
                    use_container_width=True
                )

    else:

        st.info("No transactions available")

    user_ai_assistant(customer_id)
# get details in all tables

def get_all_customers():

    return read_data(
        "SELECT * FROM customers"
    )


def get_all_accounts():

    return read_data(
        "SELECT * FROM accounts"
    )


def get_all_transactions():

    return read_data(
        "SELECT * FROM transactions"
    )

#  Management Dashboard


def show_manager_dashboard():

    st.title("🏦 Bank Management Dashboard")

    st.write(
        "Overall Banking Performance"
    )

    # Fetch complete bank data

    customers = get_all_customers()

    accounts = get_all_accounts()

    transactions = get_all_transactions()

    # Convert numeric values

    for col in ["debit", "credit"]:

        if col in transactions.columns:

            transactions[col] = pd.to_numeric(
                transactions[col],
                errors="coerce"
            ).fillna(0)

    # Total customers

    total_customers = (
        customers["customer_id"].nunique()
        if "customer_id" in customers.columns else 0
    )

    # Total credits and debits from transaction records

    total_credits = (
        transactions["credit"].sum()
        if "credit" in transactions.columns else 0
    )

    total_debits = (
        transactions["debit"].sum()
        if "debit" in transactions.columns else 0
    )

    total_transactions = len(transactions)

    # Main metrics

    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "Total Customers",
        f"{total_customers:,}"
    )

    c2.metric(
        "Total Credits",
        f"₹{total_credits:,.2f}"
    )

    c3.metric(
        "Total Debits",
        f"₹{total_debits:,.2f}"
    )

    c4.metric(
        "Total Transactions",
        f"{total_transactions:,}"
    )

    st.divider()

    # Customer table

    st.subheader("👥 All Customers")

    st.dataframe(
        customers,
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    # Customer-wise analysis

    st.subheader("Customer-wise Analysis")

    if not customers.empty:

        customer_ids = (
            customers["customer_id"]
            .dropna()
            .unique()
            .tolist()
        )

        selected_customer = st.selectbox(
            "Select Customer",
            customer_ids
        )

        selected_data = transactions[
            transactions["customer_id"] == selected_customer
        ]

        a, b, c = st.columns(3)

        a.metric(
            "Transactions",
            len(selected_data)
        )

        b.metric(
            "Customer Credits",
            f"₹{selected_data['credit'].sum():,.2f}"
            if "credit" in selected_data.columns else "₹0.00"
        )

        c.metric(
            "Customer Debits",
            f"₹{selected_data['debit'].sum():,.2f}"
            if "debit" in selected_data.columns else "₹0.00"
        )

        st.dataframe(
            selected_data,
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # Overall expense analysis

    st.subheader("📊 Overall Expense Analysis")

    if (
        not transactions.empty
        and "category" in transactions.columns
        and "debit" in transactions.columns
    ):

        expense_data = (
            transactions.groupby("category")["debit"]
            .sum()
            .reset_index()
        )

        expense_data = expense_data[
            expense_data["debit"] > 0
        ]

        if not expense_data.empty:

            fig = px.bar(
                expense_data,
                x="category",
                y="debit",
                title="Bank-wide Expenses by Category"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

    st.divider()

    # All transactions

    st.subheader("All Bank Transactions")

    st.dataframe(
        transactions,
        use_container_width=True,
        hide_index=True
    )

    management_ai_assistant()


#  SESSION STATE

if "user" not in st.session_state:
    st.session_state["user"] = None

if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []

if "page" not in st.session_state:
    st.session_state["page"] = "Login"

#  LOGIN / REGISTER FUNCTION

def show_login_page():
    
# LOGIN PAGE
    if st.session_state["page"] == "Login":

        st.subheader("Login")

        username = st.text_input(
            "Username",
            placeholder="Enter your Username"
        )

        password = st.text_input(
            "Password",
            type="password",
            placeholder="Enter your password"
        )

        if st.button("Login", use_container_width=True):

            if not username  or not password:
                st.warning("Please enter username and Password")

            else:
                user = verify_login(username, password)

                if user:

                    st.session_state["user"] = user
                    st.session_state["chat_history"] = []
                    st.success("Login Successful!")
                    st.rerun()

                else:
                    st.error("Invalid Customer ID or Password")

        st.write("New User?")

        if st.button("Register here"):
            st.session_state["page"] = "Register"
            st.rerun()

        if st.button("Forgot Password?"):
            st.session_state["page"] = "Forgot Password"
            st.rerun()


    # REGISTER PAGE
    elif st.session_state["page"] == "Register":

        st.subheader("New User Registration")

        register_type = st.radio(
            "Register As",
            ["Customer", "Manager"],
            horizontal=True
        )

        if register_type == "Customer":

            customer_id = st.text_input(
                "Customer ID",
                placeholder="Enter your Customer ID")
            username = st.text_input(
                "Username",
                placeholder="Enter your Username")

            password = st.text_input(
                "Password",
                type="password"
            )

            confirm_password = st.text_input(
                "Confirm Password",
                type="password"
            )

            if st.button("Register Customer"):

                if not customer_id or not username or not password:
                    st.error("Please fill all fields")

                elif password != confirm_password:
                    st.error("Passwords do not match")

                else:
                    success, message = register_customer(
                        customer_id,
                        username,
                        password
                    )

                    if success:
                        st.success(message)
                    else:
                        st.error(message)

        elif register_type == "Manager":

            username = st.text_input(
                "Manager Username",
                placeholder="Enter your Username")

            password = st.text_input(
                "Password",
                type="password"
            )

            confirm_password = st.text_input(
                "Confirm Password",
                type="password"
            )

          
            if st.button("Register Manager"):

                
                if len(password) < 8:
                    st.error("Password must contain at least 8 characters")

                elif password != confirm_password:
                    st.error("Passwords do not match")

                else:
                    success, message = register_manager(
                        username,
                        password
                        )

                    if success:
                        st.success(message)
                    else:
                        st.error(message)

        if st.button("Back to Login"):
            st.session_state["page"] = "Login"
            st.rerun()


    # FORGOT PASSWORD PAGE
    elif st.session_state["page"] == "Forgot Password":

        st.subheader("Forgot Password")

        st.info("Password reset functionality will be added here.")

        if st.button("Back to Login"):
            st.session_state["page"] = "Login"
            st.rerun()

#  APPLICATION STARTING POINT

if st.session_state["user"] is None:

    show_login_page()

else:

    user = st.session_state["user"]

    if user["role"] == "customer":
        show_customer_dashboard(user["customer_id"])

    elif user["role"] == "manager":
        show_manager_dashboard()