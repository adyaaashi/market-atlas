
import streamlit as st

st.set_page_config(
    page_title="Market Atlas",
    page_icon="🌐",
    layout="wide"
)

# Main heading
st.title("Market Atlas")
st.caption("Exploring the connections between global events, industries, and financial markets.")

st.divider()

# Navigation
st.sidebar.title("Market Atlas")
section = st.sidebar.radio(
    "Explore",
    ["Overview", "Companies", "Industries", "Global Events"]
)

# Main pages
if section == "Overview":
    st.header("Overview")
    st.write(
        "Market Atlas is an independent project exploring how "
        "global developments connect to companies, industries, "
        "and financial markets."
    )

    st.subheader("Explore Market Atlas")
    st.write("Use the navigation panel to explore the different sections.")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.subheader("Companies")
        st.write("Explore individual businesses and their market exposure.")

    with col2:
        st.subheader("Industries")
        st.write("Explore sectors and the relationships between industries.")

    with col3:
        st.subheader("Global Events")
        st.write("Examine developments that may influence economic activity.")

elif section == "Companies":
    st.header("Company Explorer")
    search = st.text_input("Search by company name or ticker")
    st.info("Company data has not been connected yet.")

elif section == "Industries":
    st.header("Industry Explorer")
    search = st.text_input("Search for an industry or sector")
    st.info("Industry data has not been connected yet.")

elif section == "Global Events":
    st.header("Global Events")
    search = st.text_input("Search for an event or topic")
    st.info("Event data has not been connected yet.")
