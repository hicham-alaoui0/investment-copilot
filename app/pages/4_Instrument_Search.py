import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
from invcopilot.bloomberg.session import BlpSessionManager
from invcopilot.bloomberg.instruments import InstrumentLookup

st.set_page_config(page_title="Instrument Search - Investment Copilot")
st.title("Bloomberg Instrument Search")

query = st.text_input("Search for Company or Security (e.g. 'Apple', 'Tesl')", "")
max_results = st.slider("Max Results", 5, 50, 20)

if st.button("Search"):
    if not query:
        st.warning("Please enter a query.")
    else:
        with st.spinner("Searching Bloomberg Instruments..."):
            session = BlpSessionManager()
            searcher = InstrumentLookup(session)
            
            result = searcher.search(query, max_results=max_results)
            
            if result.ok:
                df = result.data
                if df.empty:
                    st.info("No results found.")
                else:
                    st.dataframe(df, use_container_width=True)
            else:
                st.error("Search Failed")
                st.write(result.error)
