import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
from invcopilot.bloomberg.session import BlpSessionManager
from invcopilot.bloomberg.fields import FieldSearch

st.set_page_config(page_title="Field Explorer - Investment Copilot")
st.title("Bloomberg Field Explorer")

query = st.text_input("Search for Data Field (e.g. 'Price', 'Revenue')", "")
max_results = st.slider("Max Results", 10, 100, 50)

if st.button("Search"):
    if not query:
        st.warning("Please enter a query.")
    else:
        with st.spinner("Searching Bloomberg Data Dictionary..."):
            session = BlpSessionManager()
            searcher = FieldSearch(session)
            
            result = searcher.search(query, max_results=max_results)
            
            if result.ok:
                df = result.data
                if df.empty:
                    st.info("No results found.")
                else:
                    # Reorder cols if present
                    preferred_cols = ["fieldId", "mnemonic", "description", "datatype"]
                    cols = [c for c in preferred_cols if c in df.columns] + [c for c in df.columns if c not in preferred_cols]
                    st.dataframe(df[cols], use_container_width=True)
            else:
                st.error("Search Failed")
                st.write(result.error)
