import streamlit as st
import cv2
import tempfile
import os
import datetime
import re
import numpy as np
from rapidocr_onnxruntime import RapidOCR
from difflib import SequenceMatcher

# 1. ตั้งค่าหน้าเว็บ
st.set_page_config(page_title="Ultra Fast OCR - Final Color", page_icon="⚡", layout="wide")

def format_timestamp(seconds):
    return str(datetime.timedelta(seconds=int(seconds)))

def is_similar(a, b, ratio=0.65):
    """เช็คความเหมือน ถ้าเหมือนกันเกิน 65% ให้ถือว่าซ้ำ"""
    return SequenceMatcher(None, a, b).ratio() > ratio

def contains_chinese(text):
    """เช็คว่าในประโยคมีภาษาจีนหรือไม่"""
    for char in text:
        if '\u4e00' <= char <= '\u9fa5':
            return True
    return False

# 2. เตรียมที่เก็บข้อมูล
if 'output_data' not in st.session_state:
    st.session_state.output_data = ""

# --- UI หน้าจอหลัก ---
st.title("⚡ Ultra Fast OCR (Original Color & Smart Filter)")

with st.sidebar:
    st.header("⚙️ ตั้งค่า")
    step_sec = st.slider("ความถี่สแกน (วินาที)", 0.1, 2.0, 0.5) 
    st.subheader("✂️ พื้นที่ซับ (Crop)")
    y_range = st.slider("ความสูง บน-ล่าง (%)", 0, 100, (82, 98))
    x_range = st.slider("ความกว้าง ซ้าย-ขวา (%)", 0, 100, (10, 90))
    
    if st.button("🗑️ ล้างผลลัพธ์เก่า"):
        st.session_state.output_data = ""
        st.rerun()

uploaded_file = st.file_uploader("อัปโหลดวิดีโอ", type=["mp4", "mkv", "avi"])

if uploaded_file is not None:
    col_main, col_pre = st.columns([2, 1])
    
    with col_main:
        start_btn = st.button("🚀 เริ่มดึงซับทันที", type="primary")
        status_box = st.empty()
        log_box = st.empty()
        log_box.text_area("📝 ผลลัพธ์ (เฉพาะภาษาจีน ไม่ซ้ำ):", st.session_state.output_data, height=550)

    with col_pre:
        st.subheader("📸 ภาพจริงจากคลิป")
        preview_spot = st.empty()
        stop_req = st.checkbox("🛑 หยุดสแกน")

    if start_btn:
        st.session_state.output_data = "" 
        tfile = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
        tfile.write(uploaded_file.read())
        tfile.close()

        ocr = RapidOCR()
        cap = cv2.VideoCapture(tfile.name)
        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        
        step_frames = int(fps * step_sec)
        current_frame_pos = 0
        last_valid_text = ""

        # คำต้องห้าม (Watermark)
        spam_keywords = ["TG频道", "txdm", "xdm1800", "悟空搜索", "@", "vx", "VX"]

        while cap.isOpened():
            if stop_req: break
            
            cap.set(cv2.CAP_PROP_POS_FRAMES, current_frame_pos)
            ret, frame = cap.read()
            if not ret: break
            
            h, w, _ = frame.shape
            y_start, y_end = int(h * (y_range[0] / 100)), int(h * (y_range[1] / 100))
            x_start, x_end = int(w * (x_range[0] / 100)), int(w * (x_range[1] / 100))
            
            # ตัดภาพ
            crop = frame[y_start:y_end, x_start:x_end]
            
            # 🔥 1. โชว์ภาพสีจริง (Convert BGR to RGB for Streamlit)
            preview_img = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            preview_spot.image(preview_img, caption="AI กำลังดูตรงนี้...", use_container_width=True)
            status_box.info(f"⏳ เวลา: {format_timestamp(current_frame_pos / fps)}")

            # 🔥 2. ส่งภาพ Grayscale ปกติให้ AI (ไม่เร่งขาวดำ เพื่อรักษารายละเอียดตัวอักษร)
            gray_for_ocr = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            
            result, _ = ocr(gray_for_ocr)
            
            if result:
                # รวมประโยค
                raw_text = " ".join([line[1].strip() for line in result]).strip()
                
                # กรอง Watermark เบื้องต้น
                if any(x in raw_text for x in spam_keywords):
                    current_frame_pos += step_frames
                    continue

                # 🔥 3. ล้างขยะหัว-ท้าย ด้วย Regex (เก็บเฉพาะ จีน ตัวเลข และ อังกฤษนิดหน่อย)
                # ลบตัวอักษรแปลกปลอมที่อยู่ "หน้าสุด"
                current_text = re.sub(r'^[^a-zA-Z0-9\u4e00-\u9fa5]+', '', raw_text)
                # ลบตัวอักษรแปลกปลอมที่อยู่ "หลังสุด"
                current_text = re.sub(r'[^a-zA-Z0-9\u4e00-\u9fa5]+$', '', current_text)
                
                # ลบเครื่องหมายวรรคตอนจีนในประโยค
                current_text = re.sub(r'[“”‘’。．,，]', '', current_text)

                # 🔥 4. กรองขั้นสุดท้าย
                # - ต้องมีภาษาจีนอย่างน้อย 1 ตัว (แก้ซับอังกฤษเพียวๆ หลุดมา)
                # - ความยาวต้องมากกว่า 2 ตัวอักษร (แก้ขยะเช่น "学、")
                if contains_chinese(current_text) and len(current_text) > 2:
                    
                    # เช็คความซ้ำ (Similiarity Check)
                    if not is_similar(current_text, last_valid_text, ratio=0.65):
                        timestamp = format_timestamp(current_frame_pos / fps)
                        new_entry = f"[{timestamp}] {current_text}\n"
                        
                        st.session_state.output_data += new_entry
                        log_box.text_area("📝 ผลลัพธ์ (เฉพาะภาษาจีน ไม่ซ้ำ):", st.session_state.output_data, height=550)
                        
                        last_valid_text = current_text
            
            current_frame_pos += step_frames
        
        cap.release()
        try: os.unlink(tfile.name)
        except: pass
        st.success("✅ ดึงซับสำเร็จ! (สีจริง + กรองจีน)")