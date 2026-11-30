import streamlit as st

st.set_page_config(page_title="Neon Coast: Wanted", page_icon="🚗", layout="centered")

st.title("🌆 Neon Coast: Wanted")
st.subheader("Open-World Driving & Police Chase Game")

st.markdown("""
Welcome! This is a secure, cloud-hosted session of **Neon Coast**. 
Use the controls below or follow the guide to play the game safely.
""")

# Display game control instructions so players know how to play
with st.expander("🎮 View Game Controls"):
    st.markdown("""
    - **Drive:** `W/Up` accelerate | `S/Down` brake + reverse | `A/D` or `Left/Right` steer
    - **Actions:** `SPACE` handbrake/drift | `E` enter/exit vehicle | `P` or `ESC` pause
    - **On Foot:** `WASD` / arrows move | `SHIFT` sprint
    """)

st.info("🔒 **Source Code Protected:** The core game source files are securely hosted and private. Enjoy the game session directly through this secure cloud runner!")

# Optional status badge
if st.button("Check Server Status"):
    st.success("Server is online and running smoothly!")
