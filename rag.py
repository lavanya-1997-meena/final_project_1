import os
import pymysql
import pandas as pd
from sqlalchemy import create_engine
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma
from langchain_groq import ChatGroq
from dotenv import load_dotenv
from urllib.parse import quote_plus


load_dotenv()


# Load environment variables
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = quote_plus(os.getenv("DB_PASSWORD", ""))
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_NAME = os.getenv("DB_NAME")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# Database connection

engine = create_engine(
    f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}",
    pool_pre_ping=True
)

# Read all Tables
customer_df = pd.read_sql("SELECT * FROM customers",engine)
summary_df = pd.read_sql("SELECT * FROM accounts",engine)
transaction_df = pd.read_sql("SELECT * FROM transactions",engine)
feature_df = pd.read_sql("SELECT * FROM features",engine)


# Create customer text
def create_customer_text(customer_id):
    
    # Get customer details
    customer=customer_df[customer_df['customer_id']==customer_id].iloc[0]

    # Get account details
    account=summary_df[summary_df['customer_id']==customer_id].iloc[0]

    # Get transaction of this customer
    tx=transaction_df[transaction_df['customer_id']==customer_id].copy()

    # Get feature
    feature=feature_df[feature_df['customer_id']==customer_id][["feature_name", "feature_value"]]

    header = f"""
    CUSTOMER ID : {customer['customer_id']}
    CUSTOMER NAME : {customer['customer_name']}
    """

    # Customer Profile

    profile=f"""
    CUSTOMER PROFILE
    Name : {customer['customer_name']}
    Account Number : {account['account_no']}
    Account Type : {account['account_type']}
    IFSC : {account['ifsc']} 
    Branch : {account['branch']}
    Opening Balance : {account['opening_balance']}
    Closing Balance : {account['closing_balance']}
    Total Debit : {account['total_debits']}
    Total Credit : {account['total_credits']}
    Statement Peroid : {account['period_start']} TO {account['period_end']}
    """

    #Key metrics:
    feature_text=feature.to_string(index=False)

    # Spend by category 
    spend_category=tx.groupby('category')['debit'].sum()
    
    category_text="\n".join(
        f"{category} : {amount}"
        for category ,amount in spend_category.items())
    
    # Monthly Summary
    tx['date']=pd.to_datetime(tx['date'])
    tx['month']=tx['date'].dt.to_period('M')
    
    monthly=tx.groupby('month').agg(
        monthly_in=('credit', 'sum'),
        monthly_out=('debit', 'sum')
    )
    monthly_list = []
    for month, row in monthly.iterrows():
        text = f"{month}: MONEY IN {row['monthly_in']:,.2f} |"
        f"{month}: MONEY OUT {row['monthly_out']:.2f}"
        monthly_list.append(text)
    monthly_text = "\n".join(monthly_list)
    
    # Transaction details
    transaction_text = "\n".join(
        f"{row['date']} | {row['mode']} | "
        f"{row['merchant']} | {row['category']} | "
        f"debit {row['debit']} | balance {row['balance']}"
        for _, row in tx.iterrows())
    # Combine all text
    final_text= f"""
    {header}
    
    {profile.strip()}

    Key metrics:
 
    {feature_text}

    SPEND BY CATEGORY
    
    {category_text}
    
    MONTHLY SUMMARY
    
    {monthly_text}
    
    TRANSACTION SUMMARY
    
    {transaction_text}
    
    """
    final_text=final_text.replace('\\n', '\n')

    return customer['customer_id'], customer['customer_name'],final_text

# combine all customer text

def create_all_customer_texts():

    texts = []

    for cid in customer_df['customer_id'].unique():

        customer_id, customer_name, final_text = create_customer_text(cid)

        texts.append((customer_id, customer_name, final_text))

    return texts

def all_text():

    all_text=create_all_customer_texts()

# Large size text convert to documents
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
    all_documents = []

    for cid, name, text in all_text:

        documents = text_splitter.create_documents(
                    [text],
                    metadatas=[{
                             "customer_id": cid,
                              "customer_name": name
                            }]
                          )

    all_documents.extend(documents)
    print("Chunks:", len(all_documents))
    return all_documents

# Embedding and Create Vector db and LLM   
def load_rag():
    all_documents = all_text()

    print("Documents type:", type(all_documents))
    print("Total documents:", len(all_documents))

    # Create Embeddings
    embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")


    persistent_dir="Transformer_vector_store"

    # Create vector database
    vector_db=Chroma.from_documents(
              documents=all_documents,
              embedding=embeddings,
             collection_name="Transformer_Docs",
             persist_directory=persistent_dir
            )

    # Load llm
    llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)

    return vector_db, llm

# Ask questions to LLM

def ask_llm(question, customer_id):
    vector_db, llm = load_rag()

    hits = vector_db.similarity_search(question, k=8, filter={"customer_id": customer_id}) 
    if not hits:
       return "Information not available."                 
    context = "\n\n".join(h.page_content for h in hits)

    answer = llm.invoke( f"""
    Answer using only the following banking data.

    If information is not available,
    say Information not available.

    Context:
    {context}

    Question:
    {question}

    Answer:
    """)

    
    return answer.content

def ask_management_rag(question):

    vector_db, llm = load_rag()

    hits = vector_db.similarity_search(
        question,
        k=8
    )

    if not hits:
        return "Information not available."

    context = "\n\n".join(
        doc.page_content for doc in hits
    )

    answer = llm.invoke(f"""
    Answer using only the following banking data.

    Context:
    {context}

    Question:
    {question}

    Answer:
    """)

    return answer.content

r=ask_llm("How much does Thiyagarajan spend on food delivery?", "CIF00000001")
print(r)
r=ask_management_rag("How much does Thiyagarajan spend on food delivery?")
print(r)
