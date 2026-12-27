import os
import re
from datetime import date
from urllib.parse import unquote_plus
import pandas as pd
import pdfplumber
import io
import boto3
import json
from sqlalchemy import create_engine, text




DB_URL = os.environ.get("DB_URL")
print("DB_URL exists:", bool(DB_URL))

Date_re=re.compile(r"^\d{2}-\d{2}-\d{4}$")
cols = ["date", "narration", "reference", "type", "debit", "credit", "balance"]

# Function 1: Extract text from one PDF
def extract_pdf(pdf_bytes):
    

    rows = []

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
 # First page header
        header = pdf.pages[0].extract_text() or ""

        # Extract transaction tables from all pages
        for page_no, page in enumerate(pdf.pages,start=1):
            for table in page.extract_tables():
                for row in table:
                    if row and row[0] and Date_re.match(row[0].strip()):
                       rows.append(row)

    transactions_df = pd.DataFrame(rows, columns=cols)

    return header, transactions_df

def safe_search(pattern, text, flags=0):
    """Search for a pattern and return the first capture group or empty string"""
    match = re.search(pattern, text, flags)
    return match.group(1).strip() if match else None

# Customer Details
def extract_customer_details(text):
    """Extract account information from the statement"""

   
    data= {
        "customer_id": safe_search(r"Customer ID:\s*(\w+)", text),
        "customer_name": safe_search(r"Account Holder:\s*(.+?)(?:\s+Account Number|$)", text)
        }
    customer_df=pd.DataFrame([data])
    return customer_df

# Account 
def  extract_account_info(text):
    """Extract account summary information"""
    # Updated regex to handle the ■ symbol (black square) used in the PDF
    statement_period = safe_search(r"Statement Period:\s*(.+?)(?:\s+Customer|$)",text)
    
    dates = re.findall(r"\d{2}-[A-Za-z]{3}-\d{4}",statement_period or "")

    data= {
        "account_no": safe_search(r"Account Number:\s*(\d+)", text),
        "account_type": safe_search(r"Account Type:\s*(.+?)(?:\s+IFSC|$)", text),
        "ifsc": safe_search(r"IFSC Code:\s*(\w+)", text),
        "branch": safe_search(r"Branch:\s*(.+?)(?:\s+Statement|$)", text),
        "period_start": dates[0] if len(dates) == 2 else None,
        "period_end": dates[1] if len(dates) == 2 else None,
        "opening_balance": safe_search(r"Opening Balance\s+[■₹n]?([\d,]+\.\d+)", text),
        "total_credits": safe_search(r"Total Credits\s+\(\+\)\s+[■₹n]?([\d,]+\.\d+)", text),
        "total_debits": safe_search(r"Total Debits\s+\(-\)\s+[■₹n]?([\d,]+\.\d+)", text),
        "closing_balance": safe_search(r"Closing Balance\s+[■₹n]?([\d,]+\.\d+)", text),
        "total_transactions": safe_search(r"Total Transactions\s+(\d+)", text)
    }

    print("Statement Period:", statement_period)
    print("Dates Found:", dates)

    print("Period Start:", data["period_start"])
    print("Period End:", data["period_end"])

    account_df=pd.DataFrame([data])
    return account_df



def process_pdf(pdf_bytes):

    # Step 1: Extract PDF
    header, transactions_df = extract_pdf(pdf_bytes)

    # Step 2: Extract customer details
    customer_df = extract_customer_details(header)
    

    # Step 3: Extract account summary
    account_df = extract_account_info(header)

    customer_id = customer_df["customer_id"].iloc[0]

    account_no = account_df["account_no"].iloc[0]

    account_df["customer_id"] = customer_id

    transactions_df["customer_id"] = customer_id

    transactions_df["account_no"] = account_no

    
    # Step 4: Display final row counts
    print("Customer rows:", len(customer_df))
    print("Account rows:", len(account_df))
    print("Transaction rows:", len(transactions_df))
   


    # Step : Return four DataFrames
    return customer_df, account_df, transactions_df

category_rules={
   # Rent
    'Rent':['LANDLORD', 'RENT'],

   # Shopping
    'Shopping':['AMAZON','FLIPKART','MEESHO','MYNTRA','AJIO'],
    
   # Transport
    'Transport(cab)':['RAPIDO','UBER','OLA'],

   # Investments & Credit
    'Salary':['SALARY', 'PSG INDUSTRIES'],
    'Interest Income':['INT/CREDIT', 'INTEREST'],
    'Bonus': ['BONUS'],
    'Investments (SIP)':['AXISMUTUALFUND','MUTUAL','SIP'],
    'Credit Card Payment':['AXIS CREDIT CARD', 'CREDIT CARD', 'PAYMENT'],

   # Banking Transactions
    'Cash Withdrawal':['ATM CASH'],
    'Bank Charges':['BANK CHARGES'],

   # Entertainment
    'Entertainment':['HOTSTAR','BOOKMYSHOW','AMAZON PRIME','NETFLIX'],

   # Food & Dining
    'Food Delivery':['EATSURE','SWIGGY','ZOMATO'],
    'Dining Out':['ANNAPOORNA', 'JUNIOR KUPPANNA', 'SREE ANNAPOORNA', 'HOTEL ANNAPOORNA',
                    'SHREE ANANDHAAS', 'KOVAI BIRIYANI', 'A2B ADYAR ANANDA BHAVAN'],
    'Groceries':['DMART', 'MORE SUPERMARKET', 'SPAR HYPERMARKET', 'RELIANCE FRESH',
                  'NILGIRIS', 'PAZHAMUDIR NILAYAM', 'KOVAI PAZHAMUDIR','SUPERMARKET'],

   # Fuel
    'Fuel':['INDIAN OIL', 'BHARAT PETROLEUM', 'HP PETROL', 'SHELL'],

   # Healthcare
    'Health':['APOLLO','MEDPLUS','NETMEDS'],
    'Health_Insurance': ['HEALTH INSURANCE', 'PREMIUM'],

   # Bills & Utilities
    'Electricity': ['TANGEDCO'],
    'Internet': ['ACT FIBERNET', 'ACTBB'],
    'Mobile_Recharge': ['AIRTEL RECHARGE', 'JIO RECHARGE', 'VI RECHARGE'],
    'Gas': ['INDANE GAS'],
}


def categorize(row):
    for category, keywords in category_rules.items():
        if any(k in row['merchant'] for k in keywords):
            return category
    if row["merchant"] in ("NEFT OTHER", "RECEIVED FROM"):

       if row["credit"] > 0:
          return "Transfers In"

       else:
          return "Transfers Out"

    return "Uncategorized"
def merchant(narration):
    narration = str(narration or "")
    part=narration.split('/')
    mode=part[0].split('-')[0]
    if mode in ('UPI','POS','ACH'):
        return part[2]
    if mode in ('SIP','BILLPAY'):
        return part[1]
    if mode == 'ATM':
        return 'ATM CASH'
    if mode == 'NEFT':
        return 'SALARY' if 'SALARY' in narration else 'NEFT OTHER'
    if mode == 'CHG':
        return 'BANK CHARGES'
    if mode == 'INT':
        return 'INTEREST'
    return 'UNKNOWN'

# Convert Strint to Numeric
def to_numeric(s):
    s = str(s or "").replace("₹", "").replace(",", "").strip()

    try:
        return float(s)
    except (ValueError,  TypeError):
        return 0.0



# Cleaning customer details df:
def clean_customer_df(df):

    df = df.copy()
    df["customer_id"] = df["customer_id"].astype("string").str.strip()
    df["customer_name"] = df["customer_name"].astype("string").str.strip()

    return df[["customer_id", "customer_name"]]
    
    



# Cleaning Account Summary df:
def clean_account_df(df):

    df = df.copy()
    df["total_transactions"] = df["total_transactions"].astype(int)
    amount_cols=['opening_balance','total_credits','total_debits','closing_balance']
    for col in amount_cols:
        df[col] = df[col].apply(to_numeric)
    # Convert statement dates
    df["period_start"] = pd.to_datetime(df["period_start"], format="%d-%b-%Y", errors="coerce").dt.date
    df["period_end"] = pd.to_datetime(df["period_end"], format="%d-%b-%Y", errors="coerce").dt.date 
    print("Account Period Start:", df["period_start"].iloc[0])
    print("Account Period End:", df["period_end"].iloc[0])
    return df

# Cleaning Transaction df:
def clean_transaction_df(df):

    df = df.copy()
    df.columns = df.columns.str.strip().str.lower()

    amount_cols=['debit','credit','balance']
    for col in amount_cols:
            df[col] = df[col].apply(to_numeric)
    df["amount"] = df["credit"] - df["debit"]  
    df["narration"] = df["narration"].str.replace(r"\s+", " ", regex=True).str.strip()
    df["date"] = pd.to_datetime(df["date"],format="%d-%m-%Y",errors="coerce")
    df['year_month'] = df['date'].dt.strftime('%Y-%m')
    df["mode"] = df["narration"].str.split(r"[/-]", n=1, regex=True).str[0]
    df["merchant"] = df["narration"].apply(merchant)
    df['category']=df.apply(categorize, axis=1)
    return df

# feature df

NON_SPEND = ["Salary", "Interest Income", "Credit Card Payment", "Investments (SIP)"]

def build_features(customer_id, df):

    df=clean_transaction_df(df)

    
    months = max(df["year_month"].nunique(), 1)
    spend = df.loc[~df["category"].isin(NON_SPEND), "debit"].sum()
    income = df.loc[df["category"].isin(["Salary", "Interest Income"]), "credit"].sum()
    salary = df.loc[df["category"] == "Salary", "credit"].sum()
    feats = {
        "txn_count": len(df),
        "avg_balance": df["balance"].mean(),
        "min_balance": df["balance"].min(),
        "total_income": income,
        "total_spend": spend,
        "avg_monthly_income": income / months,
        "avg_monthly_salary": salary / months,
        "avg_monthly_spend": spend / months,
        "savings_rate": (income - spend) / income if income else 0.0,
    }
    feature_df= pd.DataFrame({
        "customer_id": customer_id,
        "feature_name": list(feats),
        "feature_value": [round(float(v), 2) for v in feats.values()],
        "computed_on": date.today().isoformat(),
        })
    print("Feature rows:", len(feature_df))

    return feature_df

s3 = boto3.client("s3")


def df_from_pdf(bucket, key):

    # 1. Download PDF from S3
    response = s3.get_object(Bucket=bucket, Key=key)

    # 2. Convert PDF into bytes
    pdf_bytes = response["Body"].read()

    print("PDF downloaded from S3:", key)
    print("PDF size:", len(pdf_bytes), "bytes")

    # 3. Extract three DataFrames
    customer_df, account_df, transactions_df = process_pdf(pdf_bytes)

    # 4. Clean customer Dataframe
    customer_df=clean_customer_df(customer_df)

    # 5: Clean account DataFrame
    account_df = clean_account_df(account_df)

    # 6: Clean transaction DataFrame
    transactions_df = clean_transaction_df(transactions_df)

    # 7. Build feature DataFrame
    customer_id = customer_df["customer_id"].iloc[0]
    feature_df = build_features(customer_id, transactions_df)

    print("All four DataFrames created successfully")

    return customer_df, account_df, transactions_df, feature_df

DDL=[
    # 1. Customer Info
    """
           CREATE TABLE IF NOT EXISTS customers (
    customer_id VARCHAR(50) PRIMARY KEY,
    customer_name VARCHAR(50)
    )
    """,
    # 2. Account Info
    """
           CREATE TABLE IF NOT EXISTS accounts(
    account_no       VARCHAR(30) PRIMARY KEY,
    customer_id      VARCHAR(50) NOT NULL,
    account_type     VARCHAR(40),
    ifsc             VARCHAR(30),
    branch           VARCHAR(50),
    opening_balance  DECIMAL(20,2),
    closing_balance  DECIMAL(20,2),
    total_credits    DECIMAL(20,2),
    total_debits     DECIMAL(20,2),       
    period_start     DATE, 
    period_end       DATE,              
    FOREIGN KEY (customer_id) 
    REFERENCES customers(customer_id)
    )
    """,

    # 3. Transaction Info
    """
              CREATE TABLE IF NOT EXISTS transactions (
    txn_id       INTEGER PRIMARY KEY AUTO_INCREMENT,
    account_no   VARCHAR(30) NOT NULL,
    customer_id  VARCHAR(50) NOT NULL,
    date         DATE NOT NULL,
    narration    VARCHAR(100),
    reference    VARCHAR(30) UNIQUE,
    type         VARCHAR(30),
    debit        DECIMAL(20,2),
    credit       DECIMAL(20,2),
    balance      DECIMAL(20,2),
    mode         VARCHAR(20),
    merchant     VARCHAR(30),
    category     VARCHAR(30),
    amount       DECIMAL(20,2),
    FOREIGN KEY (account_no) 
    REFERENCES accounts(account_no)
    )
    """,

    # 4. Feature Info
    """
          CREATE TABLE IF NOT EXISTS features (
    customer_id    VARCHAR(50),
    feature_name   VARCHAR(30),
    feature_value  REAL,
    computed_on    DATE,
    PRIMARY KEY (customer_id, feature_name)
    )
    """
]
def build_tables(bucket, key):

    # Receive four DataFrames
    customer_df, account_df, transactions_df, feature_df = df_from_pdf(bucket, key)

    # Create dictionary
    tables = {
        "customers": customer_df,
        "accounts": account_df,
        "transactions": transactions_df,
        "features": feature_df
    }

    return tables

def make_engine():
    kwargs = {"pool_pre_ping": True}
    if DB_URL.startswith("mysql"):
       kwargs["connect_args"] = {"connect_timeout": 15} # fail fast if RDS is unreachable
    return create_engine(DB_URL, **kwargs)


def load(engine, tables):
    acct = tables["accounts"].loc[0, "account_no"]
    cid = tables["customers"].loc[0, "customer_id"]
    with engine.begin() as conn:
         for ddl in DDL:
            conn.execute(text(ddl))
# re-running for the same customer replaces their rows (no duplicates)
         conn.execute(text("DELETE FROM transactions WHERE account_no = :a"), {"a": acct})
         conn.execute(text("DELETE FROM features WHERE customer_id = :c"), {"c": cid})
         conn.execute(text("DELETE FROM accounts WHERE account_no = :a"), {"a": acct})
         conn.execute(text("DELETE FROM customers WHERE customer_id = :c"), {"c": cid})
         for name in ["customers", "accounts", "transactions", "features"]:
             tables[name].to_sql(name, conn, if_exists="append", index=False, chunksize=500)

def process(bucket, key, engine=None):

    # Step 1: Create database engine
    engine = engine or make_engine()

    # Step 2: Extract and clean four DataFrames
    customer_df, account_df, transactions_df, feature_df = df_from_pdf(
        bucket, key
    )

    # Step 3: Get customer ID
    customer_id = customer_df["customer_id"].iloc[0]

    # Step 4: Get account number
    account_no = account_df["account_no"].iloc[0]

    # Step 5: Get transaction count
    rows = len(transactions_df)

    # Step 6: Build tables dictionary
    tables = {
        "customers": customer_df,
        "accounts": account_df,
        "transactions": transactions_df,
        "features": feature_df
    }

    # Step 7: Load into RDS
    print("Starting RDS loading")

    load(engine, tables)

    print("RDS loading completed")


    # Step 8: Print summary
    print(f"Loaded {rows} transactions")
    print(f"Customer: {customer_id}")
    print(f"Account: {account_no}")

    # Step 9: Return summary
    return {
        "customer_id": customer_id,
        "account_no": account_no,
        "rows": rows
    }

def lambda_handler(event, context):
    """Triggered by an S3 'ObjectCreated' event."""

   

s3 = boto3.client("s3")


def lambda_handler(event, context):

    print("Lambda execution started")

    results = []

    # Step 1: Process each S3 event record
    for record in event.get("Records", []):

        # Step 2: Get bucket name
        bucket = record["s3"]["bucket"]["name"]

        # Step 3: Get uploaded PDF key
        key = unquote_plus(
            record["s3"]["object"]["key"]
        )

        print("Bucket:", bucket)
        print("Uploaded file:", key)

        # Step 4: Check PDF extension
        if not key.lower().endswith(".pdf"):

            print("Skipping non-PDF:", key)
            continue

        # Step 5: Check input folder
        if not key.startswith("input/"):

            print("Skipping file outside statements folder:", key)
            continue

        # Step 6: Process PDF and load data into RDS
        result = process(bucket, key)

        # Step 7: Store processing result
        results.append(result)

    print("Lambda execution completed")

    return {
        "statusCode": 200,
        "body": json.dumps(results, default=str)
    }
