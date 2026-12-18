import { useState, useEffect, useRef } from 'react'
import api from '../../api/client'
import toast from 'react-hot-toast'
import { useNavigate } from 'react-router-dom'  // ← ADD THIS
import heroStudentsImage from '../../assets/hero-students.png'
import iieLogo from '../../assets/iie-offer-logo.png'
import * as pdfjsLib from 'pdfjs-dist/legacy/build/pdf'
import pdfWorker from 'pdfjs-dist/legacy/build/pdf.worker.min.js?url'
import * as XLSX from 'xlsx'

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorker

// ── Design tokens ─────────────────────────────────────────────────────────
const T = {
  navy: '#0f1b2d',
  navyMid: '#1a2e4a',
  navyLight: '#243b55',
  amber: '#f4a940',
  amberLight: '#fcd17a',
  teal: '#2ec4b6',
  rose: '#e84855',
  sage: '#4caf81',
  slate: '#8099b3',
  slateLight: '#b8ccdf',
  white: '#f8fafc',
  border: 'rgba(15,27,45,0.08)',
  shadow: '0 4px 24px rgba(15,27,45,0.10)',
  shadowMd: '0 8px 40px rgba(15,27,45,0.14)',
}

const getBatchDisplayName = (batch) => batch?.batch_code || batch?.display_name || batch?.batch_number || 'N/A'

const attendanceSessionText = (record) => {
  const count = Number(record.completed_session_count || 0)
  if (count > 0) return `${count} ${count === 1 ? 'Session' : 'Sessions'}`
  if (record.session_number) return `Session ${record.session_number}: ${record.session_title || ''}`
  return '-'
}

const IIE_PROUD_SLIDES = [
  {
    kicker: 'IIE Pulse',
    title: 'Welcome',
    highlight: 'IIE',
    subtitle: 'Your success starts here.',
    icon: 'fa-graduation-cap',
    color: '#5523D2',
    softColor: '#EEE7FF',
    showJoin: true,
    showHeroImage: true,
  },
  {
    kicker: 'IIE Prouds',
    title: 'Our Social Links',
    subtitle: 'Stay connected with IIE',
    icon: 'fa-share-alt',
    color: '#16A34A',
    softColor: '#DCFCE7',
    showSocial: true,
  },
  {
    kicker: 'IIE Prouds',
    title: 'ISO Certified',
    subtitle: 'Quality You Can Trust',
    note: 'ISO 9001:2015 Certified',
    icon: 'fa-certificate',
    color: '#0EA5E9',
    softColor: '#E0F2FE',
  },
  {
    kicker: 'IIE Prouds',
    title: '60K+',
    subtitle: 'Learners',
    note: 'Learn • Grow • Win',
    icon: 'fa-users',
    color: '#F59E0B',
    softColor: '#FEF3C7',
  },
  {
    kicker: 'IIE Prouds',
    title: 'Our Vision',
    subtitle: 'Building Skills for a Better Future',
    note: 'Learn. Grow. Succeed.',
    icon: 'fa-rocket',
    color: '#EC4899',
    softColor: '#FCE7F3',
  },
]

const IIE_SOCIAL_LINKS = [
  { label: 'Facebook', icon: 'fab fa-facebook-f', url: 'https://www.facebook.com/share/1B52k1NCH7/', color: '#81adff' },
  { label: 'Instagram', icon: 'fab fa-instagram', url: 'https://www.instagram.com/iie_indra_institute?igsh=MXB1OW03N3QyNmV2ag==', color: '#f68ec8' },
  { label: 'YouTube', icon: 'fab fa-youtube', url: 'https://youtube.com/@learnwithiie?si=BMpOBSpsaclE7ILw', color: '#ff8e88' },
  { label: 'Website', icon: 'fas fa-globe', url: 'https://indrainstitute.com/', color: '#80e0c5' },
]

// ── Global Styles ─────────────────────────────────────────────────────────
export function StudentStyles() {
  return (
    <style>{`
      @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;700&family=DM+Sans:wght@300;400;500;600&display=swap');

      .student-root {
        font-family: 'DM Sans', sans-serif;
        color: ${T.navy};
      }
      .student-root h1, .student-root h2, .student-root h3, 
      .student-root h4, .student-root h5 {
        font-family: 'Playfair Display', serif;
      }

      .student-card {
        background: #fff;
        border-radius: 16px;
        box-shadow: ${T.shadow};
        border: 1px solid ${T.border};
        overflow: hidden;
        margin-bottom: 24px;
      }
      .student-welcome-note { padding: 24px; border-left: 4px solid ${T.teal}; }
      .student-welcome-note h2 { margin: 0 0 8px; font-size: 24px; }
      .student-welcome-note p { margin: 0 0 16px; line-height: 1.6; }
      .student-welcome-note ul { margin: 0; padding-left: 20px; display: grid; gap: 8px; line-height: 1.55; }
      .student-certificate-celebration .student-proud-subtitle { font-size: 17px; font-weight: 600; }
      .student-certificate-celebration { height: auto; min-height: 286px; }
      .student-certificate-celebration .student-proud-slide { height: auto; min-height: 286px; }
      .student-certificate-celebration .student-proud-title { font-size: 38px; overflow-wrap: anywhere; }
      .student-certificate-celebration .student-proud-art-card { animation: studentCertificatePop .7s ease-out both; }
      @keyframes studentCertificatePop { from { transform: scale(.5) rotate(-12deg); opacity: 0; } to { transform: scale(1) rotate(0); opacity: 1; } }
      @media (prefers-reduced-motion: reduce) { .student-certificate-celebration .student-proud-art-card { animation: none; } }
      @media (max-width: 640px) { .student-certificate-celebration .student-proud-title { font-size: 28px; } }
      .student-card-header {
        padding: 16px 22px;
        border-bottom: 1px solid ${T.border};
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
      }
      .student-card-header h5 {
        margin: 0;
        font-family: 'Playfair Display';
        font-size: 17px;
        font-weight: 600;
      }

      .student-page-header {
        margin-bottom: 24px;
        padding-bottom: 18px;
        border-bottom: 2px solid ${T.border};
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 12px;
      }
      .student-page-header h3 {
        margin: 0 0 4px;
        font-size: 24px;
        background: linear-gradient(135deg, ${T.navy}, ${T.navyLight});
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
      }
      .student-page-header p {
        margin: 0;
        color: ${T.slate};
        font-size: 13.5px;
      }

      .student-table {
        width: 100%;
        border-collapse: collapse;
      }
      .student-table th {
        background: linear-gradient(135deg, ${T.navy}, ${T.navyMid});
        color: white;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: .7px;
        text-transform: uppercase;
        padding: 13px 14px;
        text-align: left;
        white-space: nowrap;
      }
      .student-table td {
        padding: 12px 14px;
        border-bottom: 1px solid ${T.border};
        font-size: 13.5px;
        color: ${T.navy};
      }
      .student-table tr:last-child td {
        border-bottom: none;
      }
      .student-table tr:hover td {
        background: rgba(244,169,64,.04);
      }

      .student-btn {
        display: inline-flex;
        align-items: center;
        gap: 7px;
        padding: 9px 18px;
        border-radius: 10px;
        border: none;
        font-family: 'DM Sans';
        font-weight: 600;
        font-size: 13px;
        cursor: pointer;
        transition: all .18s;
        white-space: nowrap;
        text-decoration: none;
      }
      .student-btn-primary {
        background: ${T.amber};
        color: ${T.navy};
      }
      .student-btn-primary:hover {
        background: ${T.amberLight};
        transform: translateY(-1px);
        box-shadow: 0 4px 14px rgba(244,169,64,.35);
      }
      .student-btn-ghost {
        background: transparent;
        color: ${T.slate};
        border: 1.5px solid ${T.border};
      }
      .student-btn-ghost:hover {
        background: ${T.white};
        color: ${T.navy};
        border-color: ${T.slateLight};
      }
      .student-btn-danger {
        background: ${T.rose};
        color: white;
      }
      .student-btn-success {
        background: ${T.sage};
        color: white;
      }
      .student-btn-sm {
        padding: 5px 12px;
        font-size: 12px;
        border-radius: 8px;
      }

      .student-input {
        padding: 9px 13px;
        border: 1.5px solid ${T.border};
        border-radius: 10px;
        font-family: 'DM Sans';
        font-size: 13px;
        outline: none;
        background: ${T.white};
        width: 100%;
        box-sizing: border-box;
        color: ${T.navy};
      }
      .student-input:focus {
        border-color: ${T.amber};
        box-shadow: 0 0 0 3px rgba(244,169,64,.15);
      }
      .student-select {
        padding: 9px 13px;
        border: 1.5px solid ${T.border};
        border-radius: 10px;
        font-family: 'DM Sans';
        font-size: 13px;
        outline: none;
        background: ${T.white};
        width: 100%;
        box-sizing: border-box;
        color: ${T.navy};
      }
      .student-label {
        display: block;
        font-weight: 600;
        font-size: 13px;
        margin-bottom: 5px;
        color: ${T.navy};
      }
      .student-fg {
        margin-bottom: 16px;
      }

      .student-stat-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: 20px;
        margin-bottom: 28px;
      }
      .student-stat-card {
        background: #fff;
        border-radius: 20px;
        padding: 20px;
        display: flex;
        align-items: center;
        gap: 16px;
        border: 1px solid ${T.border};
        box-shadow: ${T.shadow};
      }
      .student-stat-icon {
        width: 56px;
        height: 56px;
        border-radius: 18px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 24px;
      }
      .student-stat-value {
        font-size: 28px;
        font-weight: 700;
        color: ${T.navy};
        line-height: 1.2;
      }
      .student-stat-label {
        font-size: 13px;
        color: ${T.slate};
        font-weight: 500;
      }

      .student-proud-card {
        position: relative;
        overflow: hidden;
        border: 1px solid rgba(85,35,210,.12);
        background:
          radial-gradient(circle at 88% 18%, rgba(196,181,253,.22), transparent 28%),
          linear-gradient(135deg, #1f1335 0%, #1f1335 62%, #2b1850 100%);
        color: #fff;
        height: 286px;
      }
      .student-proud-card::before {
        content: '';
        position: absolute;
        inset: 0;
        background: linear-gradient(90deg, transparent, rgba(255,255,255,.08), transparent);
        transform: translateX(-100%);
        animation: studentProudSweep 3.6s ease-in-out infinite;
        pointer-events: none;
      }
      .student-proud-slide {
        position: relative;
        z-index: 1;
        height: 286px;
        padding: 34px 42px;
        box-sizing: border-box;
        display: grid;
        grid-template-columns: minmax(0, 60%) minmax(210px, 1fr);
        align-items: center;
        gap: 22px;
        animation: studentProudIn .42s ease both;
      }
      .student-proud-social-slide { display: flex; flex-direction: column; justify-content: center; align-items: flex-start; gap: 17px; }
      .student-proud-social-slide .student-proud-title { margin: 0; font-size: 31px; }
      .student-proud-social-links { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; width: 100%; }
      .student-proud-social-link { min-width: 0; min-height: 78px; display: flex; align-items: center; justify-content: center; gap: 12px; border: 1px solid rgba(255,255,255,.2); border-radius: 8px; background: rgba(255,255,255,.09); color: #fff; font-size: 18px; font-weight: 800; text-decoration: none; transition: background .2s, transform .2s; }
      .student-proud-social-link:hover, .student-proud-social-link:focus-visible { background: rgba(255,255,255,.18); transform: translateY(-3px); }
      .student-proud-social-link i { font-size: 27px; }
      .student-proud-offer { grid-template-columns: minmax(0, 1fr) 170px; }
      .student-proud-offer-copy { min-width: 0; }
      .student-proud-offer h2 { margin: 12px 0 8px; color: #fff; font-size: 34px; line-height: 1.1; overflow-wrap: anywhere; }
      .student-proud-offer p { margin: 0; color: #e9e2f7; font-size: 16px; line-height: 1.45; overflow-wrap: anywhere; white-space: pre-wrap; }
      .student-proud-offer-line { display: block; width: 95px; height: 5px; border-radius: 4px; margin-top: 14px; }
      .student-proud-offer-brand { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 15px; }
      .student-proud-offer-brand img { display: block; width: 138px; height: 72px; object-fit: contain; padding: 8px; border-radius: 5px; background: #fff; box-sizing: border-box; }
      .student-proud-offer-brand strong { color: #ddd6fe; font-size: 12px; text-align: center; }
      .student-proud-offer-logo { display: grid; place-items: center; width: 104px; height: 58px; box-sizing: border-box; }
      .student-proud-offer-logo img { width: 100%; height: 100%; padding: 0; background: transparent; filter: brightness(0) invert(1); }
      .student-proud-interest { margin-top: 16px; padding: 10px 18px; border: 1px solid #d9f3e8; border-radius: 6px; background: #d9f3e8; color: #123b30; font: inherit; font-weight: 800; cursor: pointer; }
      .student-proud-interest:disabled { opacity: .78; cursor: default; }
      @media (max-width: 640px) { .student-proud-offer { grid-template-columns: minmax(0, 1fr) 80px; gap: 10px; padding: 18px; } .student-proud-offer h2 { font-size: 23px; } .student-proud-offer p { font-size: 13px; } .student-proud-offer-brand img { width: 74px; } .student-proud-offer-brand strong { display: none; } }
      @media (max-width: 640px) { .student-proud-offer-logo { width: 64px; height: 40px; } .student-proud-offer-brand img { width: 100%; } }
      .student-proud-kicker {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 5px 10px;
        border-radius: 999px;
        font-size: 10px;
        font-weight: 900;
        letter-spacing: .04em;
        text-transform: uppercase;
      }
      .student-proud-title {
        margin: 12px 0 8px;
        color: #fff;
        font-family: 'DM Sans', sans-serif;
        font-size: clamp(34px, 4.3vw, 60px);
        font-weight: 900;
        line-height: 1.06;
      }
      .student-proud-title span {
        color: #c4b5fd;
      }
      .student-proud-subtitle {
        margin: 0;
        max-width: 420px;
        color: #ddd6fe;
        font-size: 20px;
        font-weight: 900;
        line-height: 1.42;
      }
      .student-proud-note {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        margin: 6px 0 0;
        font-size: 14px;
        font-weight: 900;
      }
      .student-proud-lines {
        display: flex;
        align-items: center;
        gap: 12px;
        margin: 18px 0;
      }
      .student-proud-line-long,
      .student-proud-line-short {
        display: block;
        height: 6px;
        border-radius: 999px;
      }
      .student-proud-line-long {
        width: 92px;
      }
      .student-proud-line-short {
        width: 54px;
      }
      .student-proud-action {
        width: 188px;
        border: 0;
        border-radius: 18px;
        padding: 13px 10px 13px 18px;
        background: #6423d2;
        color: #fff;
        font-weight: 900;
        display: inline-flex;
        align-items: center;
        justify-content: space-between;
        gap: 14px;
        box-shadow: 0 16px 34px rgba(100,35,210,.28);
      }
      .student-proud-action span {
        width: 42px;
        height: 42px;
        border-radius: 999px;
        background: #fff;
        color: #5523d2;
        display: inline-flex;
        align-items: center;
        justify-content: center;
      }
      .student-proud-badge {
        display: inline-flex;
        width: fit-content;
        border-radius: 14px;
        padding: 10px 16px;
        color: #fff;
        font-size: 14px;
        font-weight: 900;
      }
      .student-proud-visual {
        position: relative;
        height: 210px;
        display: flex;
        align-items: center;
        justify-content: center;
      }
      .student-proud-hero-img {
        width: 100%;
        max-width: 260px;
        height: 100%;
        object-fit: contain;
      }
      .student-proud-art-card {
        position: relative;
        width: 172px;
        height: 172px;
        border-radius: 36px;
        display: flex;
        align-items: center;
        justify-content: center;
        border: 1px solid rgba(255,255,255,.75);
        box-shadow: 0 18px 38px rgba(0,0,0,.18);
        animation: studentProudFloat 2.4s ease-in-out infinite;
      }
      .student-proud-art-halo {
        position: absolute;
        width: 118px;
        height: 118px;
        border-radius: 999px;
        border: 2px solid currentColor;
        opacity: .22;
      }
      .student-proud-art-icon {
        position: relative;
        width: 78px;
        height: 78px;
        border-radius: 28px;
        display: flex;
        align-items: center;
        justify-content: center;
        color: #fff;
        font-size: 34px;
      }
      .student-proud-doll-row {
        position: absolute;
        bottom: 16px;
        display: flex;
        gap: 8px;
      }
      .student-proud-doll,
      .student-proud-doll-small {
        width: 18px;
        height: 18px;
        border-radius: 999px;
        opacity: .58;
      }
      .student-proud-doll-small {
        width: 13px;
        height: 13px;
        margin-top: 5px;
        opacity: .38;
      }

      .student-live-news-card {
        position: relative;
        overflow: hidden;
        border: 1px solid rgba(46,196,182,.16);
        background:
          radial-gradient(circle at 12% 0%, rgba(244,169,64,.12), transparent 24%),
          radial-gradient(circle at 88% 8%, rgba(46,196,182,.18), transparent 28%),
          linear-gradient(135deg, rgba(15,27,45,.98), rgba(24,43,68,.96));
        color: #fff;
      }
      .student-live-news-card::before {
        content: '';
        position: absolute;
        inset: -45% auto auto -18%;
        width: 42%;
        height: 210%;
        transform: rotate(18deg);
        background: linear-gradient(90deg, transparent, rgba(255,255,255,.12), transparent);
        animation: studentNewsSweep 5.8s ease-in-out infinite;
        pointer-events: none;
      }
      .student-live-news-card .student-card-header {
        position: relative;
        border-bottom-color: rgba(255,255,255,.12);
      }
      .student-live-news-card .student-card-header h5 {
        color: #fff;
      }
      .student-live-news-card .student-card-header h5::before {
        content: '';
        display: inline-block;
        width: 9px;
        height: 9px;
        margin-right: 9px;
        border-radius: 999px;
        background: ${T.teal};
        box-shadow: 0 0 0 0 rgba(46,196,182,.7);
        animation: studentNewsLivePulse 1.65s infinite;
      }
      .student-news-refresh {
        border: 1px solid rgba(255,255,255,.18);
        background: rgba(255,255,255,.1);
        color: #fff;
        border-radius: 999px;
        padding: 7px 12px;
        display: inline-flex;
        align-items: center;
        gap: 7px;
        font-size: 12px;
        font-weight: 800;
        cursor: pointer;
        backdrop-filter: blur(10px);
        transition: transform .18s ease, background .18s ease;
      }
      .student-news-refresh:hover {
        transform: translateY(-1px);
        background: rgba(255,255,255,.16);
      }
      .student-news-refresh:disabled {
        opacity: .65;
        cursor: wait;
      }
      .student-live-news-body {
        position: relative;
        padding: 14px 22px 18px;
      }
      .student-news-carousel {
        display: grid;
        grid-template-columns: 42px minmax(0, 1fr) 42px;
        align-items: center;
        gap: 13px;
      }
      .student-news-control {
        width: 42px;
        height: 42px;
        border: 1px solid rgba(255,255,255,.16);
        border-radius: 16px;
        background: rgba(255,255,255,.09);
        color: #fff;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        cursor: pointer;
        transition: transform .18s ease, background .18s ease, border-color .18s ease;
      }
      .student-news-control:hover:not(:disabled) {
        transform: translateY(-2px) scale(1.03);
        background: rgba(255,255,255,.16);
        border-color: rgba(46,196,182,.45);
      }
      .student-news-control:disabled {
        opacity: .45;
        cursor: default;
      }
      .student-news-slide-window {
        position: relative;
        min-height: 126px;
        overflow: hidden;
        border-radius: 20px;
      }
      .student-news-slide {
        position: relative;
        min-height: 126px;
        padding: 16px 18px;
        border-radius: 20px;
        border: 1px solid rgba(255,255,255,.14);
        background:
          linear-gradient(90deg, rgba(255,255,255,.11), rgba(255,255,255,.07)),
          rgba(255,255,255,.08);
        box-shadow: 0 14px 30px rgba(0,0,0,.14);
        backdrop-filter: blur(14px);
        display: grid;
        grid-template-columns: 52px minmax(0, 1fr) auto;
        align-items: center;
        gap: 15px;
        animation:
          studentNewsSlideIn .48s ease both,
          studentNewsFlash 2.7s ease-in-out infinite;
      }
      .student-news-slide::before {
        content: '';
        position: absolute;
        top: 0;
        bottom: 0;
        left: -30%;
        width: 24%;
        border-radius: 999px;
        background: linear-gradient(90deg, transparent, rgba(255,255,255,.13), transparent);
        transform: skewX(-18deg);
        animation: studentNewsSlideShine 3.8s ease-in-out infinite;
      }
      .student-news-image {
        width: 52px;
        height: 52px;
        border-radius: 16px;
        object-fit: cover;
        position: relative;
        z-index: 1;
      }
      .student-news-icon {
        width: 52px;
        height: 52px;
        border-radius: 16px;
        display: flex;
        align-items: center;
        justify-content: center;
        background: rgba(244,169,64,.18);
        color: ${T.amberLight};
        box-shadow: inset 0 0 0 1px rgba(255,255,255,.12);
        position: relative;
        z-index: 1;
      }
      .student-news-icon i {
        animation: studentNewsIconPulse 2.4s ease-in-out infinite;
      }
      .student-news-content {
        position: relative;
        min-width: 0;
        z-index: 1;
      }
      .student-news-meta {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        color: rgba(248,250,252,.72);
        font-size: 10px;
        font-weight: 800;
        margin-bottom: 6px;
        text-transform: uppercase;
      }
      .student-news-source {
        display: flex;
        align-items: center;
        gap: 7px;
        min-width: 0;
      }
      .student-news-source span:first-child {
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .student-news-badge {
        flex: 0 0 auto;
        padding: 3px 7px;
        border-radius: 999px;
        background: rgba(232,72,85,.9);
        color: #fff;
        font-size: 9px;
        font-weight: 900;
        letter-spacing: .03em;
      }
      .student-news-content h6 {
        margin: 0;
        color: #fff;
        font-size: 15px;
        line-height: 1.28;
        font-family: 'DM Sans';
        font-weight: 800;
        display: -webkit-box;
        -webkit-line-clamp: 1;
        -webkit-box-orient: vertical;
        overflow: hidden;
      }
      .student-news-content p {
        margin: 6px 0 0;
        color: rgba(248,250,252,.76);
        font-size: 12px;
        line-height: 1.42;
        display: -webkit-box;
        -webkit-line-clamp: 1;
        -webkit-box-orient: vertical;
        overflow: hidden;
      }
      .student-news-link {
        position: relative;
        z-index: 1;
        display: inline-flex;
        align-items: center;
        gap: 7px;
        color: #fff;
        font-size: 12px;
        font-weight: 800;
        text-decoration: none;
        white-space: nowrap;
      }
      .student-news-link i {
        transition: transform .18s ease;
      }
      .student-news-link:hover i {
        transform: translate(2px, -2px);
      }
      .student-news-skeleton {
        display: grid;
        grid-template-columns: 1fr;
        gap: 14px;
      }
      .student-news-skeleton span {
        min-height: 126px;
        border-radius: 20px;
        background: linear-gradient(90deg, rgba(255,255,255,.06), rgba(255,255,255,.16), rgba(255,255,255,.06));
        background-size: 220% 100%;
        animation: studentNewsPulse 1.25s ease-in-out infinite;
      }
      .student-news-dots {
        display: flex;
        justify-content: center;
        gap: 7px;
        margin-top: 12px;
      }
      .student-news-dot {
        width: 7px;
        height: 7px;
        border: 0;
        padding: 0;
        border-radius: 999px;
        background: rgba(255,255,255,.34);
        cursor: pointer;
        transition: width .2s ease, background .2s ease;
      }
      .student-news-dot.active {
        width: 23px;
        background: ${T.teal};
      }
      .student-birthday-card {
        position: relative;
        overflow: hidden;
        min-height: 234px;
        border: 1px solid rgba(244,169,64,.28);
        background:
          radial-gradient(circle at 12% 18%, rgba(244,169,64,.28), transparent 24%),
          radial-gradient(circle at 86% 8%, rgba(232,72,85,.22), transparent 26%),
          linear-gradient(135deg, #32105f, #6423d2 52%, #0f1b2d);
        color: #fff;
        animation: studentBirthdayGlow 3.4s ease-in-out infinite;
      }
      .student-birthday-card::before,
      .student-birthday-card::after {
        content: '';
        position: absolute;
        border-radius: 999px;
        background: rgba(255,255,255,.12);
        filter: blur(1px);
        animation: studentBirthdayFloat 5.2s ease-in-out infinite;
      }
      .student-birthday-card::before {
        width: 110px;
        height: 110px;
        right: 8%;
        top: 18%;
      }
      .student-birthday-card::after {
        width: 72px;
        height: 72px;
        left: 8%;
        bottom: 12%;
        animation-delay: -1.8s;
      }
      .student-birthday-body {
        position: relative;
        z-index: 1;
        min-height: 234px;
        padding: 28px;
        display: grid;
        grid-template-columns: minmax(0, 1fr) 190px;
        align-items: center;
        gap: 20px;
      }
      .student-birthday-kicker {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        width: fit-content;
        padding: 7px 12px;
        border-radius: 999px;
        background: rgba(255,255,255,.14);
        color: #fde68a;
        font-size: 11px;
        font-weight: 900;
        letter-spacing: .08em;
        text-transform: uppercase;
      }
      .student-birthday-title {
        margin: 14px 0 8px;
        color: #fff;
        font-family: 'Playfair Display', serif;
        font-size: clamp(30px, 4.4vw, 54px);
        line-height: 1.02;
      }
      .student-birthday-title span {
        color: #fde68a;
      }
      .student-birthday-copy {
        margin: 0;
        max-width: 560px;
        color: rgba(255,255,255,.82);
        font-size: 15px;
        line-height: 1.55;
      }
      .student-birthday-art {
        position: relative;
        min-height: 172px;
      }
      .student-birthday-cake {
        position: absolute;
        left: 50%;
        bottom: 8px;
        transform: translateX(-50%);
        font-size: 84px;
        filter: drop-shadow(0 16px 22px rgba(0,0,0,.28));
        animation: studentBirthdayCake 2.6s ease-in-out infinite;
      }
      .student-birthday-balloon {
        position: absolute;
        font-size: 42px;
        animation: studentBirthdayBalloon 4.4s ease-in-out infinite;
      }
      .student-birthday-balloon.one { left: 8px; top: 8px; }
      .student-birthday-balloon.two { right: 8px; top: 24px; animation-delay: -1.2s; }
      .student-birthday-confetti {
        position: absolute;
        inset: 0;
        pointer-events: none;
        z-index: 2;
      }
      .student-birthday-confetti span {
        position: absolute;
        width: 8px;
        height: 14px;
        border-radius: 4px;
        background: #fde68a;
        animation: studentBirthdayConfetti 2.15s ease-in-out infinite;
      }
      .student-birthday-confetti span:nth-child(1) { left: 11%; top: 18%; background: #2ec4b6; }
      .student-birthday-confetti span:nth-child(2) { left: 29%; top: 10%; animation-delay: -.4s; }
      .student-birthday-confetti span:nth-child(3) { left: 48%; top: 20%; background: #e84855; animation-delay: -.9s; }
      .student-birthday-confetti span:nth-child(4) { left: 66%; top: 12%; background: #fff; animation-delay: -1.3s; }
      .student-birthday-confetti span:nth-child(5) { left: 83%; top: 25%; background: #2ec4b6; animation-delay: -1.7s; }
      .student-birthday-confetti span:nth-child(6) { left: 17%; top: 2%; width: 6px; height: 6px; background: #fff; animation-delay: -.15s; }
      .student-birthday-confetti span:nth-child(7) { left: 38%; top: 4%; width: 7px; height: 7px; background: #f4a940; animation-delay: -.75s; }
      .student-birthday-confetti span:nth-child(8) { left: 58%; top: 1%; width: 6px; height: 6px; background: #2ec4b6; animation-delay: -1.05s; }
      .student-birthday-confetti span:nth-child(9) { left: 74%; top: 6%; width: 7px; height: 7px; background: #e84855; animation-delay: -1.45s; }
      .student-birthday-confetti span:nth-child(10) { left: 91%; top: 14%; width: 6px; height: 6px; background: #fde68a; animation-delay: -1.9s; }
      .student-birthday-burst {
        position: absolute;
        inset: 0;
        z-index: 0;
        pointer-events: none;
      }
      .student-birthday-burst span {
        position: absolute;
        width: 16px;
        height: 16px;
        border-radius: 999px;
        border: 2px solid rgba(253,230,138,.9);
        animation: studentBirthdayBurst 1.85s ease-out infinite;
      }
      .student-birthday-burst span:nth-child(1) { right: 16%; top: 20%; }
      .student-birthday-burst span:nth-child(2) { left: 42%; top: 18%; border-color: rgba(46,196,182,.9); animation-delay: -.65s; }
      .student-birthday-burst span:nth-child(3) { right: 30%; bottom: 22%; border-color: rgba(255,255,255,.75); animation-delay: -1.2s; }
      @keyframes studentNewsSweep {
        0%, 42% { transform: translateX(-40%) rotate(18deg); opacity: 0; }
        52% { opacity: 1; }
        72%, 100% { transform: translateX(360%) rotate(18deg); opacity: 0; }
      }
      @keyframes studentNewsLivePulse {
        0% { box-shadow: 0 0 0 0 rgba(46,196,182,.7); }
        70% { box-shadow: 0 0 0 9px rgba(46,196,182,0); }
        100% { box-shadow: 0 0 0 0 rgba(46,196,182,0); }
      }
      @keyframes studentNewsSlideIn {
        0% { opacity: 0; transform: translateX(32px) scale(.985); }
        100% { opacity: 1; transform: translateX(0) scale(1); }
      }
      @keyframes studentNewsFlash {
        0%, 100% { border-color: rgba(255,255,255,.14); box-shadow: 0 14px 30px rgba(0,0,0,.14); }
        50% { border-color: rgba(46,196,182,.44); box-shadow: 0 18px 38px rgba(46,196,182,.14); }
      }
      @keyframes studentNewsSlideShine {
        0%, 35% { left: -30%; opacity: 0; }
        50% { opacity: 1; }
        80%, 100% { left: 108%; opacity: 0; }
      }
      @keyframes studentNewsIconPulse {
        0%, 100% { transform: scale(1); opacity: .9; }
        50% { transform: scale(1.12); opacity: 1; }
      }
      @keyframes studentNewsPulse {
        0% { background-position: 0% 50%; }
        100% { background-position: 220% 50%; }
      }
      @keyframes studentProudIn {
        0% { opacity: 0; transform: translateX(26px) scale(.985); }
        100% { opacity: 1; transform: translateX(0) scale(1); }
      }
      @keyframes studentProudSweep {
        0%, 45% { transform: translateX(-100%); opacity: 0; }
        60% { opacity: 1; }
        100% { transform: translateX(100%); opacity: 0; }
      }
      @keyframes studentProudFloat {
        0%, 100% { transform: translateY(0); }
        50% { transform: translateY(-10px); }
      }
      @keyframes studentProudOrbit {
        0% { transform: rotate(0deg) scale(1); }
        100% { transform: rotate(360deg) scale(1); }
      }
      @keyframes studentBirthdayFloat {
        0%, 100% { transform: translateY(0) scale(1); opacity: .7; }
        50% { transform: translateY(-18px) scale(1.04); opacity: 1; }
      }
      @keyframes studentBirthdayGlow {
        0%, 100% { box-shadow: 0 12px 34px rgba(85,35,210,.22); }
        50% { box-shadow: 0 18px 48px rgba(244,169,64,.22); }
      }
      @keyframes studentBirthdayCake {
        0%, 100% { transform: translateX(-50%) translateY(0) rotate(-2deg) scale(1); }
        45% { transform: translateX(-50%) translateY(-11px) rotate(2deg) scale(1.04); }
        58% { transform: translateX(-50%) translateY(-3px) rotate(-1deg) scale(.98); }
      }
      @keyframes studentBirthdayBalloon {
        0%, 100% { transform: translateY(0) rotate(-5deg) scale(1); }
        35% { transform: translateY(-22px) rotate(6deg) scale(1.05); }
        70% { transform: translateY(-9px) rotate(-3deg) scale(.98); }
      }
      @keyframes studentBirthdayConfetti {
        0% { transform: translateY(-18px) rotate(0deg) scale(.8); opacity: 0; }
        45% { opacity: 1; }
        100% { transform: translateY(118px) rotate(230deg) scale(1.1); opacity: 0; }
      }
      @keyframes studentBirthdayBurst {
        0% { transform: scale(.3); opacity: 0; }
        22% { opacity: 1; }
        100% { transform: scale(5.8); opacity: 0; }
      }
      @media (max-width: 640px) {
        .student-proud-social-slide { gap: 12px; text-align: left; }
        .student-proud-social-slide .student-proud-title { font-size: 27px; }
        .student-proud-social-links { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .student-proud-social-link { min-height: 61px; gap: 8px; font-size: 14px; }
        .student-proud-social-link i { font-size: 22px; }
        .student-proud-slide {
          grid-template-columns: minmax(0, 1fr);
          height: 330px;
          padding: 22px;
          gap: 12px;
          text-align: center;
        }
        .student-proud-card {
          height: 330px;
        }
        .student-proud-action {
          margin: 0 auto;
        }
        .student-proud-kicker,
        .student-proud-note {
          margin-left: auto;
          margin-right: auto;
        }
        .student-proud-visual {
          height: 120px;
        }
        .student-proud-hero-img {
          max-width: 190px;
        }
        .student-proud-art-card {
          width: 108px;
          height: 108px;
          border-radius: 28px;
        }
        .student-proud-art-halo {
          width: 78px;
          height: 78px;
        }
        .student-proud-art-icon {
          width: 58px;
          height: 58px;
          border-radius: 22px;
          font-size: 26px;
        }
        .student-live-news-body {
          padding: 14px;
        }
        .student-news-carousel {
          grid-template-columns: 36px minmax(0, 1fr) 36px;
          gap: 8px;
        }
        .student-news-control {
          width: 36px;
          height: 36px;
          border-radius: 13px;
        }
        .student-news-slide {
          grid-template-columns: minmax(0, 1fr);
          min-height: 118px;
          padding: 14px;
        }
        .student-news-image,
        .student-news-icon {
          display: none;
        }
        .student-news-link {
          margin-top: 8px;
        }
        .student-birthday-body {
          grid-template-columns: 1fr;
          padding: 22px;
          text-align: center;
        }
        .student-birthday-kicker {
          margin: 0 auto;
        }
        .student-birthday-art {
          min-height: 138px;
        }
      }

      .student-challenge-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        gap: 18px;
      }
      .student-challenge-card,
      .student-challenge-play {
        border-radius: 18px;
        border: 1px solid ${T.border};
        background: #fff;
        box-shadow: ${T.shadow};
      }
      .student-challenge-card {
        padding: 20px;
        overflow: hidden;
        position: relative;
      }
      .student-challenge-card::before {
        content: '';
        position: absolute;
        inset: 0 0 auto 0;
        height: 4px;
        background: linear-gradient(90deg, ${T.teal}, ${T.amber}, ${T.rose});
      }
      .student-challenge-card-top {
        display: flex;
        gap: 14px;
        align-items: flex-start;
      }
      .student-challenge-icon,
      .student-challenge-state-icon {
        width: 46px;
        height: 46px;
        border-radius: 16px;
        display: flex;
        align-items: center;
        justify-content: center;
        color: #fff;
        background: linear-gradient(135deg, ${T.navy}, ${T.teal});
        box-shadow: 0 12px 28px rgba(46,196,182,.18);
      }
      .student-challenge-kicker {
        color: ${T.teal};
        font-size: 11px;
        font-weight: 900;
        letter-spacing: .08em;
        text-transform: uppercase;
      }
      .student-challenge-card h4,
      .student-challenge-hero h3,
      .student-challenge-question-card h3 {
        margin: 4px 0;
        color: ${T.navy};
        font-weight: 900;
      }
      .student-challenge-card p,
      .student-challenge-hero p,
      .student-challenge-state p {
        margin: 0;
        color: ${T.slate};
      }
      .student-challenge-progress {
        height: 9px;
        border-radius: 999px;
        background: rgba(15,27,45,.08);
        overflow: hidden;
        margin: 18px 0 14px;
      }
      .student-challenge-progress span {
        display: block;
        height: 100%;
        border-radius: inherit;
        background: linear-gradient(90deg, ${T.teal}, ${T.amber});
      }
      .student-challenge-mini {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        margin-bottom: 18px;
      }
      .student-challenge-mini span,
      .student-challenge-hero-stats span {
        padding: 7px 10px;
        border-radius: 999px;
        background: rgba(15,27,45,.06);
        color: ${T.slate};
        font-size: 12px;
        font-weight: 700;
      }
      .student-challenge-play {
        overflow: hidden;
      }
      .student-challenge-hero {
        padding: 22px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        background:
          radial-gradient(circle at 8% 0%, rgba(244,169,64,.14), transparent 28%),
          linear-gradient(135deg, rgba(15,27,45,.98), rgba(26,46,74,.94));
      }
      .student-challenge-hero h3,
      .student-challenge-hero p {
        color: #fff;
      }
      .student-challenge-hero-stats {
        display: flex;
        gap: 8px;
        flex-wrap: wrap;
        justify-content: flex-end;
      }
      .student-challenge-hero-stats span {
        color: #fff;
        background: rgba(255,255,255,.12);
      }
      .student-challenge-state {
        padding: 34px 22px;
        text-align: center;
      }
      .student-challenge-state-icon {
        margin: 0 auto 14px;
      }
      .student-challenge-state h3 {
        color: ${T.navy};
        margin: 0 0 8px;
        font-weight: 900;
      }
      .student-challenge-question-card {
        margin: 22px;
        padding: 22px;
        border: 1px solid ${T.border};
        border-radius: 18px;
        background: #fff;
      }
      .student-challenge-question-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        color: ${T.teal};
        font-size: 12px;
        font-weight: 900;
        text-transform: uppercase;
      }
      .student-challenge-session {
        margin-top: 12px;
        color: ${T.slate};
        font-size: 13px;
        font-weight: 700;
      }
      .student-challenge-options {
        display: grid;
        gap: 11px;
        margin-top: 18px;
      }
      .student-challenge-option {
        border: 1px solid ${T.border};
        border-radius: 14px;
        background: #fff;
        color: ${T.navy};
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 13px 14px;
        text-align: left;
        font-weight: 700;
        cursor: pointer;
        transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease;
      }
      .student-challenge-option:hover,
      .student-challenge-option.selected {
        transform: translateY(-2px);
        border-color: rgba(46,196,182,.5);
        box-shadow: 0 12px 26px rgba(46,196,182,.12);
      }
      .student-challenge-option span {
        width: 30px;
        height: 30px;
        border-radius: 10px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        color: #fff;
        background: ${T.navy};
        flex: 0 0 30px;
      }
      .student-challenge-option.selected span {
        background: ${T.teal};
      }
      .student-challenge-actions {
        padding: 0 22px 22px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        color: ${T.slate};
        font-weight: 800;
      }
      @media (max-width: 720px) {
        .student-challenge-hero,
        .student-challenge-actions {
          flex-direction: column;
          align-items: stretch;
        }
      }

      .student-modal-overlay {
        position: fixed;
        inset: 0;
        background: rgba(0,0,0,0.5);
        z-index: 1000;
        display: flex;
        align-items: center;
        justify-content: center;
        overflow-y: auto;
      }
      .student-modal {
        background: #fff;
        border-radius: 20px;
        width: 100%;
        max-height: 90vh;
        margin: 20px;
        display: flex;
        flex-direction: column;
      }
      .student-modal-header {
        padding: 20px 28px;
        border-bottom: 1px solid ${T.border};
        display: flex;
        align-items: center;
        justify-content: space-between;
      }
      .student-modal-header h5 {
        margin: 0;
        font-family: 'Playfair Display', serif;
        font-size: 20px;
        font-weight: 600;
        color: ${T.navy};
      }
      .student-modal-close {
        background: #f1f5f9;
        border: none;
        width: 36px;
        height: 36px;
        border-radius: 50%;
        cursor: pointer;
        font-size: 16px;
        color: ${T.slate};
      }
      .student-modal-body {
        padding: 28px;
        overflow-y: auto;
        flex: 1;
      }

      .student-badge {
        display: inline-flex;
        align-items: center;
        padding: 3px 10px;
        border-radius: 20px;
        font-size: 11.5px;
        font-weight: 600;
        white-space: nowrap;
      }

      .student-empty {
        padding: 60px;
        text-align: center;
        color: ${T.slate};
      }
      .student-empty-icon {
        font-size: 48px;
        opacity: 0.2;
        margin-bottom: 16px;
      }

      .student-alert-info {
        background: #e4f2fd;
        border-radius: 10px;
        padding: 10px 14px;
        font-size: 13px;
        color: #1260a0;
      }
      .student-alert-warning {
        background: #fef5e4;
        border-radius: 10px;
        padding: 10px 14px;
        font-size: 13px;
        color: #8a5a00;
      }

      .student-divider {
        border: none;
        border-top: 1px solid ${T.border};
        margin: 20px 0;
      }
      .student-row-grid-2 {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 16px;
      }
      .student-row-grid-4 {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 16px;
      }
      @media (max-width: 1100px) {
        .student-row-grid-4 {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
      }
      @media (max-width: 640px) {
        .student-row-grid-2, .student-row-grid-4 {
          grid-template-columns: 1fr;
        }
      }

      .student-session-card {
        background: #fff;
        border-radius: 16px;
        padding: 18px;
        border: 1px solid ${T.border};
        margin-bottom: 12px;
      }

      @keyframes studentSpin {
        to { transform: rotate(360deg); }
      }
      .student-spin {
        width: 40px;
        height: 40px;
        border: 3px solid ${T.border};
        border-top-color: ${T.amber};
        border-radius: 50%;
        animation: studentSpin 1s linear infinite;
        margin: 40px auto;
      }
    `}</style>
  )
}

// ── Shared Components ──────────────────────────────────────────────────────
export function StudentSpin() {
  return (
    <div style={{ padding: 56, textAlign: 'center' }}>
      <div className="student-spin" />
    </div>
  )
}

export function StudentEmpty({ msg = 'No data found.', icon = 'fa-inbox' }) {
  return (
    <div className="student-empty">
      <div className="student-empty-icon"><i className={`fas ${icon}`} /></div>
      <p style={{ margin: 0, fontFamily: "'Playfair Display'", fontSize: 16 }}>{msg}</p>
    </div>
  )
}

export function StudentBadge({ text, variant = 'default' }) {
  const variants = {
    success: { bg: '#e8f8f0', color: '#1a6b3e' },
    danger: { bg: '#fdeaec', color: '#9b1c27' },
    warning: { bg: '#fef5e4', color: '#8a5a00' },
    info: { bg: '#e4f2fd', color: '#1260a0' },
    pending: { bg: '#fff3cd', color: '#664d03' },
    default: { bg: '#f0f3f7', color: T.slate },
  }
  const s = variants[variant] || variants.default
  return <span className="student-badge" style={{ background: s.bg, color: s.color }}>{text}</span>
}

export function StudentModal({ open, onClose, title, children, size = 'lg' }) {
  if (!open) return null
  const maxW = { xl: 960, lg: 820, md: 600, sm: 460 }[size] || 820
  return (
    <div className="student-modal-overlay" onClick={e => e.target === e.currentTarget && onClose()}>
      <div className="student-modal" style={{ maxWidth: maxW }}>
        <div className="student-modal-header">
          <h5>{title}</h5>
          <button className="student-modal-close" onClick={onClose}>✕</button>
        </div>
        <div className="student-modal-body">{children}</div>
      </div>
    </div>
  )
}

export function StudentPageHeader({ title, sub, btn }) {
  return (
    <div className="student-page-header">
      <div><h3>{title}</h3>{sub && <p>{sub}</p>}</div>
      {btn}
    </div>
  )
}

export function StudentSectionHeader({ title, count, actions }) {
  return (
    <div className="student-card-header">
      <h5>{title}{count != null && <span style={{ color: T.slate, fontWeight: 400, fontSize: 14, marginLeft: 8 }}>({count})</span>}</h5>
      {actions}
    </div>
  )
}

export function IIEProudCarousel({ activeIndex, slides = IIE_PROUD_SLIDES, interestedIds = [], interestPending = false, onInterest, onHoldStart, onHoldEnd }) {
  const slide = slides[activeIndex] || slides[0]

  return (
    <div className="student-card student-proud-card" onPointerDown={onHoldStart} onPointerUp={onHoldEnd} onPointerCancel={onHoldEnd} onPointerLeave={onHoldEnd}>
      {slide.courseOffer ? <div key={slide.id} className="student-proud-slide student-proud-offer">
        <div className="student-proud-offer-copy"><div className="student-proud-kicker" style={{ backgroundColor: slide.softColor, color: slide.color }}><i className="fas fa-graduation-cap" /> COURSE OFFER</div><h2>{slide.title}</h2><p>{slide.subtitle}</p><span className="student-proud-offer-line" style={{ backgroundColor: slide.color }} /><button className="student-proud-interest" type="button" disabled={interestPending || interestedIds.includes(slide.id)} onClick={() => onInterest?.(slide.id)}>{interestedIds.includes(slide.id) ? 'Interested' : interestPending ? 'Sending...' : "I'm Interested"}</button></div>
        <div className="student-proud-offer-brand"><div className="student-proud-offer-logo"><img src={iieLogo} alt="IIE" /></div><strong>Learn. Grow. Succeed.</strong></div>
      </div> : slide.showSocial ? <div key={slide.title} className="student-proud-slide student-proud-social-slide">
        <div className="student-proud-kicker" style={{ backgroundColor: slide.softColor, color: slide.color }}><i className="fas fa-share-alt" /> IIE Prouds</div>
        <h2 className="student-proud-title">Our Social Links</h2>
        <div className="student-proud-social-links">
          {IIE_SOCIAL_LINKS.map(link => <a key={link.label} className="student-proud-social-link" href={link.url} target="_blank" rel="noopener noreferrer" aria-label={`Visit IIE on ${link.label}`}>
            <i className={link.icon} style={{ color: link.color }} aria-hidden="true" /><span>{link.label}</span>
          </a>)}
        </div>
      </div> : <div key={slide.title} className="student-proud-slide">
        <div>
          <div className="student-proud-kicker" style={{ backgroundColor: slide.softColor, color: slide.color }}>
            <i className={`fas ${slide.icon}`} />
            {slide.kicker}
          </div>
          <h2 className="student-proud-title">
            {slide.title}
            {slide.highlight ? <> <span>{slide.highlight}</span></> : null}
          </h2>
          <p className="student-proud-subtitle">{slide.subtitle}</p>
          {slide.note ? <p className="student-proud-note" style={{ color: slide.color }}>{slide.note}</p> : null}
          <div className="student-proud-lines">
            <span className="student-proud-line-long" style={{ backgroundColor: slide.color }} />
            <span className="student-proud-line-short" style={{ backgroundColor: slide.color }} />
          </div>
          {slide.showJoin ? (
            <button className="student-proud-action" type="button" onClick={() => window.open(STUDENT_JOIN_FORM_URL, '_blank', 'noopener,noreferrer')}>
              Join Us
              <span><i className="fas fa-arrow-right" /></span>
            </button>
          ) : (
            <div className="student-proud-badge" style={{ backgroundColor: slide.color }}>IIE Proud</div>
          )}
        </div>
        <div className="student-proud-visual" aria-hidden="true">
          {slide.showHeroImage ? (
            <img className="student-proud-hero-img" src={heroStudentsImage} alt="" />
          ) : (
            <div className="student-proud-art-card" style={{ backgroundColor: slide.softColor, color: slide.color }}>
              <span className="student-proud-art-halo" />
              <span className="student-proud-art-icon" style={{ backgroundColor: slide.color }}>
                <i className={`fas ${slide.icon}`} />
              </span>
              <span className="student-proud-doll-row">
                <span className="student-proud-doll" style={{ backgroundColor: slide.color }} />
                <span className="student-proud-doll-small" style={{ backgroundColor: slide.color }} />
              </span>
            </div>
          )}
        </div>
      </div>}
    </div>
  )
}

const STUDENT_FEEDBACK_FORM_URL = 'https://docs.google.com/forms/d/e/1FAIpQLScO29CvpRNB0057OxNROPr0IVPH6dAZZpueHFRRespT0g1E_A/viewform'
const STUDENT_FEEDBACK_EMBED_URL = `${STUDENT_FEEDBACK_FORM_URL}?embedded=true`
const STUDENT_FEEDBACK_INTERVAL_MS = 20 * 24 * 60 * 60 * 1000
const STUDENT_FEEDBACK_LAST_PROMPT_KEY = 'iie_student_feedback_last_prompt_at'
const STUDENT_JOIN_FORM_URL = 'https://forms.gle/nKXHiEnnZHZeegig7'

export function StudentDashboard() {
  const [data, setData] = useState(null)
  const [courseOffers, setCourseOffers] = useState([])
  const [interestedOfferIds, setInterestedOfferIds] = useState([])
  const [interestPending, setInterestPending] = useState(false)
  const [newCertificate, setNewCertificate] = useState(null)
  const [liveNews, setLiveNews] = useState([])
  const [activeNewsIndex, setActiveNewsIndex] = useState(0)
  const [activeProudIndex, setActiveProudIndex] = useState(0)
  const [proudSlideHeld, setProudSlideHeld] = useState(false)
  const [newsLoading, setNewsLoading] = useState(true)
  const [loading, setLoading] = useState(true)
  const [showFeedbackPrompt, setShowFeedbackPrompt] = useState(false)
  const feedbackTimerRef = useRef(null)
  const navigate = useNavigate()  // ← ADD THIS

  useEffect(() => {
    api.get('/dashboard/student/').then(r => setData(r.data)).finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    let active = true
    const refreshOffers = () => api.get('/course-offers/', { params: { _: Date.now() } }).then(({ data: response }) => {
      if (active) setCourseOffers(Array.isArray(response?.results) ? response.results : Array.isArray(response) ? response : [])
    }).catch(() => { if (active) setCourseOffers([]) })
    refreshOffers()
    const timer = setInterval(refreshOffers, 10000)
    const onVisible = () => { if (document.visibilityState === 'visible') refreshOffers() }
    document.addEventListener('visibilitychange', onVisible)
    return () => { active = false; clearInterval(timer); document.removeEventListener('visibilitychange', onVisible) }
  }, [])

  useEffect(() => {
    if (!data?.student?.student_id) return
    let active = true
    setInterestedOfferIds([])
    api.get('/course-offers/interests/', { params: { _: Date.now() } }).then(({ data: response }) => {
      if (active) setInterestedOfferIds(response.offer_ids || [])
    }).catch(() => {})
    return () => { active = false }
  }, [data?.student?.student_id])

  const expressOfferInterest = async (offerId) => {
    if (interestPending || interestedOfferIds.includes(offerId)) return
    setInterestPending(true)
    try {
      await api.post(`/course-offers/${offerId}/interest/`)
      setInterestedOfferIds(ids => [...ids, offerId])
      toast.success('Thanks! Our counselor will contact you soon.')
    } catch {
      toast.error('Could not send your interest. Please try again.')
    } finally { setInterestPending(false) }
  }

  const offerSlides = courseOffers.map((offer, index) => ({
    id: offer.id, courseOffer: true, title: offer.course_name, subtitle: offer.description,
    color: ['#0EA5E9', '#16A34A', '#F59E0B', '#EC4899'][index % 4],
    softColor: ['#E0F2FE', '#DCFCE7', '#FEF3C7', '#FCE7F3'][index % 4],
  }))
  const proudSlides = [...IIE_PROUD_SLIDES.slice(0, 2), ...(offerSlides.length ? offerSlides : IIE_PROUD_SLIDES.slice(2))]

  useEffect(() => {
    const studentId = data?.student?.student_id
    if (!studentId) return undefined
    let active = true
    const checkCertificates = () => api.get('/student/certificates/').then(({ data: response }) => {
      if (!active) return
      const unseen = (response?.results || []).find(item => !localStorage.getItem(`iie_certificate_seen_${studentId}_${item.id}`))
      if (unseen) setNewCertificate(unseen)
    }).catch(() => {})
    checkCertificates()
    const timer = setInterval(checkCertificates, 60000)
    return () => { active = false; clearInterval(timer) }
  }, [data?.student?.student_id])

  useEffect(() => {
    let alive = true
    setNewsLoading(true)
    api.get('/news/?refresh=1')
      .then(r => {
        if (!alive) return
        const rows = Array.isArray(r.data?.results) ? r.data.results : Array.isArray(r.data) ? r.data : []
        setLiveNews(rows.slice(0, 4))
        setActiveNewsIndex(0)
      })
      .catch(() => {
        if (alive) setLiveNews([])
      })
      .finally(() => {
        if (alive) setNewsLoading(false)
      })
    return () => {
      alive = false
    }
  }, [])

  useEffect(() => {
    if (liveNews.length <= 1) return undefined
    const timer = setInterval(() => {
      setActiveNewsIndex(index => (index + 1) % liveNews.length)
    }, 4200)
    return () => clearInterval(timer)
  }, [liveNews.length])

  useEffect(() => {
    setActiveProudIndex(0)
  }, [proudSlides.length])

  useEffect(() => {
    if (proudSlideHeld || proudSlides.length <= 1) return undefined
    const timer = setInterval(() => {
      setActiveProudIndex(index => (index + 1) % proudSlides.length)
    }, 5000)
    return () => clearInterval(timer)
  }, [proudSlides.length, proudSlideHeld])

  const scheduleFeedbackPrompt = (delay = STUDENT_FEEDBACK_INTERVAL_MS) => {
    if (feedbackTimerRef.current) clearTimeout(feedbackTimerRef.current)
    feedbackTimerRef.current = setTimeout(() => setShowFeedbackPrompt(true), delay)
  }

  useEffect(() => {
    const lastPromptAt = Number(localStorage.getItem(STUDENT_FEEDBACK_LAST_PROMPT_KEY) || 0)
    const elapsed = Date.now() - lastPromptAt
    const delay = lastPromptAt ? Math.max(STUDENT_FEEDBACK_INTERVAL_MS - elapsed, 0) : STUDENT_FEEDBACK_INTERVAL_MS
    scheduleFeedbackPrompt(delay)
    return () => {
      if (feedbackTimerRef.current) clearTimeout(feedbackTimerRef.current)
    }
  }, [])

  const closeFeedbackPrompt = () => {
    localStorage.setItem(STUDENT_FEEDBACK_LAST_PROMPT_KEY, String(Date.now()))
    setShowFeedbackPrompt(false)
    scheduleFeedbackPrompt()
  }

  const moveNews = direction => {
    if (!liveNews.length) return
    setActiveNewsIndex(index => (
      direction === 'next'
        ? (index + 1) % liveNews.length
        : (index - 1 + liveNews.length) % liveNews.length
    ))
  }

  if (loading) return <div className="student-root"><StudentStyles /><StudentSpin /></div>

  const assignedBatchIds = new Set()
  ;(data?.student?.assigned_batches || []).forEach(batch => {
    if (batch?.id != null) assignedBatchIds.add(batch.id)
  })
  ;(data?.student?.enrolled_courses || []).forEach(course => {
    ;(course?.batches || []).forEach(batch => {
      if (batch?.id != null) assignedBatchIds.add(batch.id)
    })
  })
  const assignedBatchesCount = assignedBatchIds.size || (data?.student?.assigned_batch ? 1 : 0)
  const birthdayWish = data?.birthday_wish
  const isBirthday = Boolean(birthdayWish?.is_birthday)
  const closeCertificateGreeting = () => {
    if (newCertificate) localStorage.setItem(`iie_certificate_seen_${data?.student?.student_id}_${newCertificate.id}`, '1')
    setNewCertificate(null)
  }

  const stats = [
    { label: 'My Batches', value: assignedBatchesCount, icon: 'fa-layer-group', color: T.navy, bgColor: 'rgba(15,27,45,0.1)', to: '/student/batches' },
    { label: 'Quizzes', value: data?.quizzes_count ?? 0, icon: 'fa-question-circle', color: T.teal, bgColor: 'rgba(46,196,182,0.1)', to: '/student/quiz' },
    { label: 'Tests', value: data?.tests_count ?? 0, icon: 'fa-file-alt', color: T.navy, bgColor: 'rgba(15,27,45,0.1)', to: '/student/tests' },
    { label: 'Materials', value: data?.materials_count ?? 0, icon: 'fa-book', color: T.amber, bgColor: 'rgba(244,169,64,0.1)', to: '/student/materials' },
  ]

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader
        title={`👋 Welcome, ${data?.student?.first_name || 'Student'}!`}
        sub={`Student ID: ${data?.student?.student_id || '—'} · Batch: ${data?.student?.assigned_batch_code || data?.student?.assigned_batch_number || 'Not assigned'}`}
      />
      <StudentModal open={showFeedbackPrompt} onClose={closeFeedbackPrompt} title="Student Feedback" size="xl">
        <iframe
          title="Student Feedback Form"
          src={STUDENT_FEEDBACK_EMBED_URL}
          style={{ width: '100%', height: '72vh', border: 0, borderRadius: 12, background: '#fff' }}
        />
      </StudentModal>
      {newCertificate ? (
        <section className="student-card student-proud-card student-certificate-celebration" role="status" aria-label="Certificate ready">
          <div className="student-proud-slide">
            <div>
              <div className="student-proud-kicker" style={{ backgroundColor: '#dcfce7', color: '#166534' }}>
                <i className="fas fa-award" aria-hidden="true" /> Certificate issued
              </div>
              <h2 className="student-proud-title">Congratulations, <span>{data?.student?.first_name || 'Student'}!</span></h2>
              <p className="student-proud-subtitle">Your {newCertificate.course_name} certificate is ready. We wish you every success in your career ahead.</p>
              <div className="student-proud-lines" aria-hidden="true">
                <span className="student-proud-line-long" style={{ backgroundColor: '#4caf81' }} />
                <span className="student-proud-line-short" style={{ backgroundColor: '#f4a940' }} />
              </div>
              <button type="button" className="student-proud-action" onClick={() => { closeCertificateGreeting(); navigate('/student/certificates') }}>
                View Certificate <span><i className="fas fa-arrow-right" aria-hidden="true" /></span>
              </button>
            </div>
            <div className="student-proud-visual" aria-hidden="true">
              <div className="student-proud-art-card" style={{ backgroundColor: '#dcfce7', color: '#166534' }}>
                <span className="student-proud-art-halo" />
                <span className="student-proud-art-icon" style={{ backgroundColor: '#166534' }}><i className="fas fa-certificate" /></span>
              </div>
            </div>
          </div>
        </section>
      ) : data?.is_joining_day ? (
        <section className="student-card student-welcome-note" aria-label="Welcome to IIE">
          <h2>Welcome to IIE, {data?.student?.first_name || 'Student'}!</h2>
          <p>We are delighted to have you with us. Please keep these course completion requirements in mind from your first day:</p>
          <ul>
            <li>Maintain at least 90% attendance.</li>
            <li>Complete at least seven tests and seven quizzes, meeting the required passing score for each.</li>
            <li>Pay your course fees in full by the applicable due dates.</li>
            <li>Confirm every session as completed after your trainer marks it complete.</li>
          </ul>
        </section>
      ) : <IIEProudCarousel activeIndex={activeProudIndex} slides={proudSlides} interestedIds={interestedOfferIds} interestPending={interestPending} onInterest={expressOfferInterest} onHoldStart={() => setProudSlideHeld(true)} onHoldEnd={() => setProudSlideHeld(false)} />}
      {isBirthday ? (
        <div className="student-card student-birthday-card">
          <div className="student-birthday-confetti" aria-hidden="true">
            <span /><span /><span /><span /><span />
            <span /><span /><span /><span /><span />
          </div>
          <div className="student-birthday-burst" aria-hidden="true">
            <span /><span /><span />
          </div>
          <div className="student-birthday-body">
            <div>
              <div className="student-birthday-kicker">
                <i className="fas fa-wand-magic-sparkles" />
                Birthday Celebration
              </div>
              <h2 className="student-birthday-title">
                Happy Birthday, <span>{birthdayWish?.student_name || data?.student?.first_name || 'Student'}!</span>
              </h2>
              <p className="student-birthday-copy">
                Wishing you a bright year filled with learning, confidence, success, and beautiful new milestones.
              </p>
            </div>
            <div className="student-birthday-art" aria-hidden="true">
              <span className="student-birthday-balloon one">🎈</span>
              <span className="student-birthday-balloon two">🎉</span>
              <span className="student-birthday-cake">🎂</span>
            </div>
          </div>
        </div>
      ) : (
      <div className="student-card student-live-news-card">
        <StudentSectionHeader
          title="📰 Live Technology News"
          count={liveNews.length}
          actions={
            <button
              className="student-news-refresh"
              type="button"
              onClick={() => {
                setNewsLoading(true)
                api.get('/news/?refresh=1')
                  .then(r => {
                    const rows = Array.isArray(r.data?.results) ? r.data.results : Array.isArray(r.data) ? r.data : []
                    setLiveNews(rows.slice(0, 4))
                    setActiveNewsIndex(0)
                  })
                  .catch(() => toast.error('Failed to load live news'))
                  .finally(() => setNewsLoading(false))
              }}
              disabled={newsLoading}
            >
              <i className={`fas ${newsLoading ? 'fa-spinner fa-spin' : 'fa-sync-alt'}`} />
              {newsLoading ? 'Loading' : 'Refresh'}
            </button>
          }
        />
        <div className="student-live-news-body">
          {newsLoading && liveNews.length === 0 ? (
            <div className="student-news-skeleton">
              {[0, 1, 2].map(i => <span key={i} />)}
            </div>
          ) : liveNews.length === 0 ? (
            <StudentEmpty msg="No live news available right now." icon="fa-newspaper" />
          ) : (
            <div>
              {(() => {
                const item = liveNews[activeNewsIndex] || liveNews[0]
                const publishedAt = item.published_at || item.publishedDate || item.created_at
                const link = item.original_url || item.originalUrl
                const image = item.image_url || item.imageUrl || item.image
                return (
                  <div className="student-news-carousel">
                    <button
                      type="button"
                      className="student-news-control"
                      onClick={() => moveNews('prev')}
                      disabled={liveNews.length <= 1}
                    >
                      <i className="fas fa-chevron-left" />
                    </button>
                    <div className="student-news-slide-window">
                      <article key={item.id || `${item.title}-${activeNewsIndex}`} className="student-news-slide">
                        {image ? (
                          <img className="student-news-image" src={image} alt="" />
                        ) : (
                          <div className="student-news-icon">
                            <i className="fas fa-bolt" />
                          </div>
                        )}
                        <div className="student-news-content">
                          <div className="student-news-meta">
                            <div className="student-news-source">
                              <span>{item.source || 'Google News'}</span>
                              <span className="student-news-badge">Latest</span>
                            </div>
                            <span>{publishedAt ? new Date(publishedAt).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }) : 'Live'}</span>
                          </div>
                          <h6>{item.title}</h6>
                          <p>{item.message || 'Latest technology update from live news feed.'}</p>
                        </div>
                        {link && (
                          <a href={link} target="_blank" rel="noreferrer" className="student-news-link">
                            Read more <i className="fas fa-arrow-up-right-from-square" />
                          </a>
                        )}
                      </article>
                    </div>
                    <button
                      type="button"
                      className="student-news-control"
                      onClick={() => moveNews('next')}
                      disabled={liveNews.length <= 1}
                    >
                      <i className="fas fa-chevron-right" />
                    </button>
                  </div>
                )
              })()}
              <div className="student-news-dots">
                {liveNews.map((item, idx) => (
                  <button
                    key={item.id || idx}
                    type="button"
                    className={`student-news-dot ${activeNewsIndex === idx ? 'active' : ''}`}
                    onClick={() => setActiveNewsIndex(idx)}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
      )}
      <div className="student-stat-grid">
        {stats.map((stat, idx) => (
          <div
            key={idx}
            className="student-stat-card"
            onClick={() => stat.to && navigate(stat.to)}
            style={{
              cursor: 'pointer',
              transition: 'all 0.2s ease',
              border: '1px solid transparent',
            }}
            onMouseEnter={e => {
              e.currentTarget.style.transform = 'translateY(-4px)'
              e.currentTarget.style.boxShadow = `0 8px 24px ${stat.color}33`
              e.currentTarget.style.borderColor = stat.color
            }}
            onMouseLeave={e => {
              e.currentTarget.style.transform = 'translateY(0)'
              e.currentTarget.style.boxShadow = ''
              e.currentTarget.style.borderColor = 'transparent'
            }}
          >
            <div className="student-stat-icon" style={{ background: stat.bgColor, color: stat.color }}>
              <i className={`fas ${stat.icon}`} />
            </div>
            <div style={{ flex: 1 }}>
              <div className="student-stat-value">{stat.value}</div>
              <div className="student-stat-label">{stat.label}</div>
            </div>
            <i className="fas fa-arrow-right" style={{ color: stat.color, opacity: 0.4, fontSize: 12 }} />
          </div>
        ))}
      </div>
      {data?.announcements?.length > 0 && (
        <div className="student-card">
          <StudentSectionHeader title="📢 Recent Announcements" />
          <div style={{ padding: '0 22px 22px 22px' }}>
            {data.announcements.slice(0, 5).map((a, idx) => (
              <div key={a.id} style={{
                padding: '14px 0',
                borderBottom: idx < data.announcements.slice(0, 5).length - 1 ? `1px solid ${T.border}` : 'none'
              }}>
                <div style={{ fontWeight: 600, marginBottom: 6, fontSize: 14, color: T.navy }}>
                  {a.title}
                  {a.is_important && <StudentBadge text="Important" variant="danger" style={{ marginLeft: 8 }} />}
                </div>
                <p style={{ color: T.slate, fontSize: 13, margin: 0 }}>{a.message}</p>
                <div style={{ fontSize: 11, color: T.slateLight, marginTop: 8, display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                  <span>
                    <i className="fas fa-user-circle" style={{ marginRight: 6 }} />
                    {a.source === 'trainer' ? 'Mentor' : a.source === 'counselor' ? 'Counsellor' : 'Admin'}
                  </span>
                  <span>
                    <i className="far fa-calendar-alt" style={{ marginRight: 6 }} />
                    {new Date(a.created_at).toLocaleDateString('en-IN')}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export function StudentLoginRatingHistory() {
  const [weeks, setWeeks] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get('/student/login-rating/history/?limit=8')
      .then(r => setWeeks(r.data?.weeks || []))
      .catch(() => toast.error('Failed to load login star history'))
      .finally(() => setLoading(false))
  }, [])

  const formatWeek = week => {
    if (!week?.week_start || !week?.week_end) return 'Week'
    return `${new Date(week.week_start).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })} - ${new Date(week.week_end).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}`
  }

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="⭐ Login Star History" sub="Previous weekly login ratings" />
      {loading ? <StudentSpin /> : (
        <div className="student-card">
          <StudentSectionHeader title="Previous Weeks" count={weeks.length} />
          <div style={{ padding: 22, display: 'grid', gap: 14 }}>
            {weeks.length === 0 ? <StudentEmpty msg="No previous ratings yet." icon="fa-star" /> : weeks.map(week => (
              <div key={week.week_start} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, padding: 16, border: `1px solid ${T.border}`, borderRadius: 14, background: '#fff' }}>
                <div>
                  <div style={{ fontWeight: 800, color: T.navy }}>{formatWeek(week)}</div>
                  <div style={{ fontSize: 12, color: T.slate, marginTop: 4 }}>Starts at 5 stars. Low usage reduces stars.</div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <div style={{ display: 'flex', gap: 3 }}>
                    {[0, 1, 2, 3, 4].map(i => <i key={i} className={i < (week.stars || 0) ? 'fas fa-star' : 'far fa-star'} style={{ color: i < (week.stars || 0) ? '#f59e0b' : '#d8c7a2' }} />)}
                  </div>
                  <strong style={{ color: T.navy }}>{week.stars || 0}/5</strong>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export function StudentChallenge() {
  const [challenges, setChallenges] = useState([])
  const [selected, setSelected] = useState(null)
  const [today, setToday] = useState(null)
  const [answers, setAnswers] = useState({})
  const [currentIndex, setCurrentIndex] = useState(0)
  const [loading, setLoading] = useState(true)
  const [dayLoading, setDayLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const loadChallenges = () => {
    setLoading(true)
    api.get('/student/challenge/')
      .then(r => setChallenges(r.data?.results || r.data || []))
      .catch(() => toast.error('Failed to load challenge details'))
      .finally(() => setLoading(false))
  }

  useEffect(() => { loadChallenges() }, [])

  const openChallenge = challenge => {
    setSelected(challenge)
    setToday(null)
    setAnswers({})
    setCurrentIndex(0)
    setDayLoading(true)
    api.get('/student/challenge/today/', { params: { course_id: challenge.course, batch_id: challenge.batch } })
      .then(r => setToday(r.data))
      .catch(err => toast.error(err.response?.data?.error || 'Unable to open challenge'))
      .finally(() => setDayLoading(false))
  }

  const submitDay = async () => {
    const day = today?.day
    const questions = day?.questions || []
    if (!day || questions.length !== 5) return
    if (Object.keys(answers).length !== 5) {
      toast.error('Please answer all 5 questions')
      return
    }
    setSubmitting(true)
    try {
      const payload = questions.map(q => ({ question_id: q.question, selected_answer: answers[q.question] }))
      const res = await api.post(`/student/challenge/day/${day.id}/submit/`, { answers: payload })
      setToday(res.data)
      setSelected(res.data?.challenge || selected)
      toast.success('Challenge submitted!')
      loadChallenges()
    } catch (err) {
      toast.error(err.response?.data?.error || 'Submit failed')
    } finally {
      setSubmitting(false)
    }
  }

  const activeDay = today?.day
  const questions = activeDay?.questions || []
  const currentQuestion = questions[currentIndex]
  const activeChallenge = today?.challenge || selected
  const isCompleted = today?.state === 'completed' || activeDay?.status === 'completed'

  const ChallengeCard = ({ challenge }) => {
    const progress = Math.min(100, Number(challenge.progress_percentage || 0))
    return (
      <div className="student-challenge-card">
        <div className="student-challenge-card-top">
          <div className="student-challenge-icon"><i className="fas fa-bolt" /></div>
          <div>
            <div className="student-challenge-kicker">Daily Activity</div>
            <h4>{challenge.course_name || 'Course Challenge'}</h4>
            <p>{challenge.batch_code || challenge.batch_number || 'Assigned batch'}</p>
          </div>
        </div>
        <div className="student-challenge-progress">
          <span style={{ width: `${progress}%` }} />
        </div>
        <div className="student-challenge-mini">
          <span><strong>{challenge.completed_days || 0}/15</strong> Days</span>
          <span><strong>{challenge.current_streak || 0}</strong> Streak</span>
          <span><strong>{challenge.completed_sessions || 0}/{challenge.total_sessions || 0}</strong> Sessions</span>
        </div>
        <button className="student-btn student-btn-primary" onClick={() => openChallenge(challenge)}>
          {challenge.status === 'completed' ? 'View Achievement' : challenge.start_date ? 'Continue Challenge' : 'Start Challenge'}
        </button>
      </div>
    )
  }

  const ChallengeState = ({ icon, title, text }) => (
    <div className="student-challenge-state">
      <div className="student-challenge-state-icon"><i className={`fas ${icon}`} /></div>
      <h3>{title}</h3>
      <p>{text}</p>
      {activeChallenge && (
        <div className="student-challenge-mini" style={{ justifyContent: 'center' }}>
          <span><strong>{activeChallenge.current_streak || 0}</strong> Streak</span>
          <span><strong>{activeChallenge.completed_days || 0}/15</strong> Completed</span>
        </div>
      )}
    </div>
  )

  if (loading) return <div className="student-root"><StudentStyles /><StudentSpin /></div>

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader
        title="⚡ Daily Activity"
        sub="Daily gamified MCQ practice from your completed sessions"
        btn={selected && <button className="student-btn student-btn-ghost" onClick={() => { setSelected(null); setToday(null) }}>Back to Challenges</button>}
      />

      {!selected ? (
        <div className="student-challenge-grid">
          {challenges.length === 0 ? <StudentEmpty msg="No challenge courses available yet." icon="fa-bolt" /> : challenges.map(challenge => (
            <ChallengeCard key={`${challenge.course}-${challenge.batch}`} challenge={challenge} />
          ))}
        </div>
      ) : dayLoading ? <StudentSpin /> : (
        <div className="student-challenge-play">
          <div className="student-challenge-hero">
            <div>
              <div className="student-challenge-kicker">Daily Activity</div>
              <h3>{activeChallenge?.course_name || 'Daily Skillset'}</h3>
              <p>{activeChallenge?.batch_code || activeChallenge?.batch_number || 'Assigned batch'}</p>
            </div>
            <div className="student-challenge-hero-stats">
              <span>{activeChallenge?.completed_days || 0}/15 Done</span>
              <span>{activeChallenge?.current_streak || 0} Streak</span>
            </div>
          </div>

          {today?.state === 'insufficient_questions' ? (
            <ChallengeState icon="fa-hourglass-half" title="Daily Activity Not Ready" text="Your completed sessions do not have enough daily activity questions yet. Please try again later." />
          ) : today?.state === 'outside_window' ? (
            <ChallengeState icon="fa-calendar-times" title="Daily Activity Window Closed" text="This daily activity is outside the active window." />
          ) : isCompleted ? (
            <ChallengeState icon="fa-trophy" title={activeChallenge?.status === 'completed' ? 'Daily Activity Completed!' : `Day ${activeDay?.day_number || activeChallenge?.completed_days || 0} Complete`} text={`Score ${activeDay?.score ?? activeChallenge?.total_score ?? 0}/${activeDay?.total_questions || 5}`} />
          ) : activeDay && currentQuestion ? (
            <>
              <div className="student-challenge-question-card">
                <div className="student-challenge-question-top">
                  <span>Day {activeDay.day_number}/15</span>
                  <span>Question {currentIndex + 1} of {questions.length}</span>
                </div>
                <div className="student-challenge-session">
                  Session {currentQuestion.source_session_number || '-'} · {currentQuestion.source_session_title || 'Completed topic'}
                </div>
                <h3>{currentQuestion.question_text}</h3>
                <div className="student-challenge-options">
                  {currentQuestion.options.map(option => {
                    const selectedAnswer = answers[currentQuestion.question] === option.key
                    return (
                      <button
                        key={option.key}
                        type="button"
                        className={`student-challenge-option ${selectedAnswer ? 'selected' : ''}`}
                        onClick={() => setAnswers(prev => ({ ...prev, [currentQuestion.question]: option.key }))}
                      >
                        <span>{option.key}</span>
                        {option.text}
                      </button>
                    )
                  })}
                </div>
              </div>
              <div className="student-challenge-actions">
                <button className="student-btn student-btn-ghost" disabled={currentIndex === 0} onClick={() => setCurrentIndex(i => Math.max(i - 1, 0))}>Previous</button>
                <span>{Object.keys(answers).length}/5 answered</span>
                {currentIndex < questions.length - 1 ? (
                  <button className="student-btn student-btn-primary" onClick={() => setCurrentIndex(i => i + 1)}>Next</button>
                ) : (
                  <button className="student-btn student-btn-primary" disabled={submitting} onClick={submitDay}>{submitting ? 'Submitting...' : 'Submit'}</button>
                )}
              </div>
            </>
          ) : (
            <ChallengeState icon="fa-circle-question" title="No Challenge Today" text="There is no active challenge available for this course and batch." />
          )}
        </div>
      )}
    </div>
  )
}

// ── STUDENT ATTENDANCE ─────────────────────────────────────────────────────
export function StudentAnnouncements() {
  const [announcements, setAnnouncements] = useState([])
  const [activeSource, setActiveSource] = useState('counselor')
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [viewModal, setViewModal] = useState(null)

  useEffect(() => {
    api.get('/student/announcements/?sources=admin,counselor,trainer')
      .then(r => {
        const data = r.data || {}
        const items = data.results || [
          ...(data.admin || []),
          ...(data.counselor || []),
          ...(data.trainer || []),
        ]
        setAnnouncements((Array.isArray(items) ? items : []).filter(item => ['admin', 'counselor', 'trainer'].includes(item.source)))
      })
      .catch(() => toast.error('Failed to load announcements'))
      .finally(() => setLoading(false))
  }, [])

  const sources = [
    { key: 'admin', label: 'Admin Announcement', icon: 'fa-user-shield' },
    { key: 'counselor', label: 'Counsellor Announcement', icon: 'fa-user-tie' },
    { key: 'trainer', label: 'Mentor Announcement', icon: 'fa-chalkboard-teacher' },
  ]
  const counts = sources.reduce((acc, source) => {
    acc[source.key] = announcements.filter(item => item.source === source.key).length
    return acc
  }, {})
  const filtered = announcements
    .filter(item => item.source === activeSource)
    .filter(item => `${item.title} ${item.message} ${item.announcement_type} ${item.source_label} ${item.audience_label}`.toLowerCase().includes(search.toLowerCase()))

  const TYPE_META = {
    important: { bg: '#fdeaec', color: T.rose, label: 'Important', icon: 'fa-exclamation-triangle' },
    holiday: { bg: '#fef5e4', color: T.amber, label: 'Holiday', icon: 'fa-umbrella-beach' },
    event: { bg: '#e8f8f0', color: T.sage, label: 'Event', icon: 'fa-calendar-star' },
    update: { bg: '#e4f2fd', color: T.teal, label: 'Update', icon: 'fa-sync-alt' },
    general: { bg: '#f0f3f7', color: T.slate, label: 'General', icon: 'fa-bullhorn' },
    exam: { bg: '#e4f2fd', color: T.navy, label: 'Exam', icon: 'fa-file-alt' },
    course: { bg: '#e8f8f0', color: T.sage, label: 'Course', icon: 'fa-book-open' },
  }
  const TypeBadge = ({ type }) => {
    const m = TYPE_META[type] || TYPE_META.general
    return <span style={{ background: m.bg, color: m.color, padding: '4px 11px', borderRadius: 20, fontSize: 11, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 5 }}><i className={`fas ${m.icon}`} />{m.label}</span>
  }

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="Announcements" sub="Admin, counsellor, and mentor updates" />

      <div className="student-card" style={{ padding: 16 }}>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
          {sources.map(source => {
            const active = activeSource === source.key
            return (
              <button
                key={source.key}
                className={`student-btn ${active ? 'student-btn-primary' : 'student-btn-ghost'}`}
                onClick={() => setActiveSource(source.key)}
                style={{ flex: '1 1 150px', justifyContent: 'center' }}
              >
                <i className={`fas ${source.icon}`} /> {source.label}
                <span style={{ background: active ? 'rgba(15,27,45,.18)' : '#f0f3f7', color: active ? T.navy : T.slate, padding: '2px 8px', borderRadius: 999, fontSize: 11 }}>{counts[source.key] || 0}</span>
              </button>
            )
          })}
        </div>
        <input className="student-input" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search announcements" />
      </div>

      <div className="student-card">
        <StudentSectionHeader title={`${sources.find(s => s.key === activeSource)?.label} Announcements`} count={filtered.length} />
        {loading ? <StudentSpin /> : filtered.length === 0 ? (
          <StudentEmpty msg="No announcements found." icon="fa-bullhorn" />
        ) : (
          <div style={{ padding: 18, display: 'grid', gap: 12 }}>
            {filtered.map(item => (
              <div key={item.id} style={{ border: `1px solid ${T.border}`, borderRadius: 12, padding: 16, background: '#fff' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 15, color: T.navy }}>{item.title}</div>
                    <div style={{ color: T.slate, fontSize: 12, marginTop: 4 }}>
                {item.source === 'trainer' ? 'Mentor' : item.source === 'admin' ? 'Admin' : 'Counsellor'}
                {item.audience_label ? ` - ${item.audience_label}` : ''}
                    </div>
                  </div>
                  <TypeBadge type={item.announcement_type} />
                </div>
                <p style={{ margin: '0 0 12px', color: T.navyMid, lineHeight: 1.65, whiteSpace: 'pre-wrap' }}>{item.message}</p>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                  <span style={{ color: T.slate, fontSize: 12 }}><i className="far fa-calendar-alt" style={{ marginRight: 6 }} />{item.created_at ? new Date(item.created_at).toLocaleString('en-IN') : ''}</span>
                  <button className="student-btn student-btn-sm student-btn-ghost" onClick={() => setViewModal(item)}><i className="fas fa-eye" /> View</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <StudentModal open={!!viewModal} onClose={() => setViewModal(null)} title="Announcement Details" size="md">
        {viewModal && (
          <div>
            <div style={{ display: 'flex', gap: 10, marginBottom: 14, flexWrap: 'wrap' }}>
              <TypeBadge type={viewModal.announcement_type} />
              <span style={{ color: T.slate, fontSize: 12 }}>{viewModal.source === 'trainer' ? 'Mentor' : viewModal.source === 'admin' ? 'Admin' : 'Counsellor'}{viewModal.audience_label ? ` - ${viewModal.audience_label}` : ''}</span>
            </div>
            <h4 style={{ margin: '0 0 10px', color: T.navy }}>{viewModal.title}</h4>
            <div style={{ background: '#f8fafc', borderRadius: 10, padding: 16, whiteSpace: 'pre-wrap', lineHeight: 1.7 }}>{viewModal.message}</div>
          </div>
        )}
      </StudentModal>
    </div>
  )
}

export function StudentAttendance() {
  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(true)
  const [staffFilter, setStaffFilter] = useState('all')
  const params = new URLSearchParams(window.location.search)
  const batchId = params.get('batch_id')
  const courseId = params.get('course_id')
  const batchNumber = params.get('batch_number')
  const courseName = params.get('course_name')

  useEffect(() => {
    setLoading(true)
    setStaffFilter('all')
    const query = new URLSearchParams({ student: 'me' })
    if (courseId) query.set('course_id', courseId)
    else if (batchId) query.set('batch', batchId)
    api.get(`/attendance/?${query.toString()}`)
      .then(r => setRecords(r.data.results || r.data))
      .catch(() => setRecords([]))
      .finally(() => setLoading(false))
  }, [batchId, courseId])

  const staffOptions = Array.from(
    records.reduce((map, record) => {
      const key = String(record.staff || record.staff_id || record.marked_by || '')
      if (key && !map.has(key)) {
        map.set(key, {
          id: key,
          name: record.marked_by || 'Staff',
        })
      }
      return map
    }, new Map()).values()
  ).sort((a, b) => a.name.localeCompare(b.name))

  const filteredRecords = records.filter(record => {
    const recordStaffKey = String(record.staff || record.staff_id || record.marked_by || '')
    return staffFilter === 'all' || recordStaffKey === staffFilter
  })

  const present = filteredRecords.filter(r => r.status === 'Present').length
  const pct = filteredRecords.length ? Math.round(present / filteredRecords.length * 100) : 0

  const stats = [
    { label: 'Attendance Rate', value: `${pct}%`, icon: 'fa-chart-line', color: T.sage, bgColor: 'rgba(76,175,129,0.1)' },
    { label: 'Present Days', value: present, icon: 'fa-check-circle', color: T.navy, bgColor: 'rgba(15,27,45,0.1)' },
    { label: 'Absent Days', value: filteredRecords.length - present, icon: 'fa-times-circle', color: T.rose, bgColor: 'rgba(232,72,85,0.1)' },
  ]

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader
        title="My Attendance"
        sub={courseName || batchNumber ? `${courseName || 'Course'}${batchNumber ? ` - ${batchNumber}` : ''}` : 'Track your attendance records'}
      />
      <div className="student-stat-grid">
        {stats.map((stat, idx) => (
          <div key={idx} className="student-stat-card">
            <div className="student-stat-icon" style={{ background: stat.bgColor, color: stat.color }}>
              <i className={`fas ${stat.icon}`} />
            </div>
            <div>
              <div className="student-stat-value">{stat.value}</div>
              <div className="student-stat-label">{stat.label}</div>
            </div>
          </div>
        ))}
      </div>
      <div className="student-card">
        <StudentSectionHeader title="Attendance Records" count={filteredRecords.length} />
        {loading ? <StudentSpin /> : records.length === 0 ? (
          <StudentEmpty msg="No attendance records found" icon="fa-calendar-alt" />
        ) : (
          <>
            {staffOptions.length > 1 && (
              <div style={{ padding: '14px 18px 0' }}>
                <div style={{ display: 'inline-flex', flexWrap: 'wrap', gap: 6, padding: 5, border: `1px solid ${T.border}`, borderRadius: 12, background: T.white }}>
                  <button
                    type="button"
                    onClick={() => setStaffFilter('all')}
                    style={{
                      border: 'none',
                      borderRadius: 9,
                      padding: '8px 13px',
                      cursor: 'pointer',
                      background: staffFilter === 'all' ? T.amber : 'transparent',
                      color: staffFilter === 'all' ? T.navy : T.slate,
                      fontWeight: 700,
                    }}
                  >
                    All
                  </button>
                  {staffOptions.map(staff => {
                    const active = staffFilter === staff.id
                    return (
                      <button
                        key={staff.id}
                        type="button"
                        onClick={() => setStaffFilter(staff.id)}
                        style={{
                          border: 'none',
                          borderRadius: 9,
                          padding: '8px 13px',
                          cursor: 'pointer',
                          background: active ? T.amber : 'transparent',
                          color: active ? T.navy : T.slate,
                          fontWeight: 700,
                        }}
                      >
                        {staff.name}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
            {filteredRecords.length === 0 ? (
              <StudentEmpty msg="No attendance records found for selected staff" icon="fa-filter" />
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="student-table">
                  <thead><tr><th>Date</th><th>Batch</th><th>Trainer</th><th>Session / Module</th><th>Status</th></tr></thead>
                  <tbody>
                    {filteredRecords.map(r => (
                      <tr key={r.id}>
                        <td>{r.date}</td>
                        <td>{r.batch_code || r.display_name || r.batch_number}</td>
                        <td>{r.marked_by || '-'}</td>
                        <td>{attendanceSessionText(r)}</td>
                        <td><StudentBadge text={r.status} variant={r.status === 'Present' ? 'success' : 'danger'} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

// ── STUDENT SESSIONS ──────────────────────────────────────────────────────
export function StudentBatches() {
  const navigate = useNavigate()
  const [batches, setBatches] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    api.get('/student/batches/')
      .then(r => setBatches(r.data.results || r.data || []))
      .catch(() => setBatches([]))
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="student-root"><StudentStyles /><StudentSpin /></div>

  const attendanceUrl = (batch) => {
    const query = new URLSearchParams()
    if (batch.id) query.set('batch_id', batch.id)
    if (batch.course_id) query.set('course_id', batch.course_id)
    if (batch.batch_number) query.set('batch_number', batch.batch_number)
    if (batch.course_name_display || batch.course_name) query.set('course_name', batch.course_name_display || batch.course_name)
    return `/student/attendance?${query.toString()}`
  }

  const trainerSchedule = (batch) => {
    const trainers = Array.isArray(batch.trainers) ? batch.trainers : []
    if (trainers.length) {
      return trainers.map(trainer => ({
        name: trainer.name || 'Trainer',
        timing: trainer.batch_timing || batch.batch_timing || 'N/A',
      }))
    }
    const names = Array.isArray(batch.trainer_names) ? batch.trainer_names : []
    return names.length
      ? names.map(name => ({ name, timing: batch.batch_timing || 'N/A' }))
      : [{ name: batch.faculty_name || 'N/A', timing: batch.batch_timing || 'N/A' }]
  }

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="My Batches" sub="All courses and batches assigned to you" />
      {batches.length === 0 ? (
        <div className="student-card"><StudentEmpty msg="No batches assigned yet" icon="fa-layer-group" /></div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 18 }}>
          {batches.map(batch => (
            <div key={batch.id} className="student-card" style={{ marginBottom: 0 }}>
              <div style={{ padding: 20 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 14 }}>
                  <div
                    className="student-stat-icon"
                    style={{
                      background: batch.is_completed_course || batch.status === 'Completed' ? '#e8f8f0' : 'rgba(15,27,45,0.1)',
                      color: batch.is_completed_course || batch.status === 'Completed' ? T.sage : T.navy,
                    }}
                  >
                    <i className={`fas ${batch.is_completed_course || batch.status === 'Completed' ? 'fa-circle-check' : 'fa-layer-group'}`} />
                  </div>
                  <div>
                    <h4 style={{ margin: 0, fontSize: 20 }}>{batch.course_name_display || batch.course_name || 'Course'}</h4>
                    <div style={{ color: T.slate, fontSize: 13 }}>{getBatchDisplayName(batch)}</div>
                  </div>
                </div>
                <div style={{ display: 'grid', gap: 8, fontSize: 14, marginBottom: 16 }}>
                  <div>
                    <strong>Trainer(s):</strong>{' '}
                    <StudentBadge
                      text={batch.trainer_status || 'Current Trainer'}
                      variant={batch.is_previous_assignment ? 'warning' : 'success'}
                    />
                    <div style={{ display: 'grid', gap: 4, marginTop: 6 }}>
                      {trainerSchedule(batch).map((trainer, index) => (
                        <div key={`${trainer.name}-${index}`}>
                          {trainer.name} <span style={{ color: T.slate }}>- {trainer.timing}</span>
                        </div>
                      ))}
                    </div>
                    {batch.previous_trainer_name && (
                      <div style={{ marginTop: 7, color: T.slate, fontSize: 13 }}>
                        <strong>Previous trainer completion:</strong>{' '}
                        {batch.previous_trainer_name} - {batch.previous_trainer_completed_sessions || 0}/{batch.previous_trainer_total_sessions || batch.total_sessions || 0} sessions completed
                      </div>
                    )}
                  </div>
                  <div><strong>Batch:</strong> {getBatchDisplayName(batch)}</div>
                  <div><strong>Duration:</strong> {batch.start_date || 'N/A'} to {batch.end_date || 'N/A'}</div>
                  <div><strong>Logsheet:</strong> {batch.total_sessions || 0} sessions, {batch.completed_sessions || 0} completed ({batch.progress_percentage || 0}%)</div>
                  <div>
                    <strong>Status:</strong>{' '}
                    <StudentBadge
                      text={batch.assignment_status || batch.status || 'Active'}
                      variant={batch.is_previous_assignment ? 'warning' : 'success'}
                    />
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="student-btn student-btn-primary"
                    onClick={() => navigate(`/student/sessions?batch_id=${batch.id}`)}
                  >
                    <i className="fas fa-book-open" /> View Sessions
                  </button>
                  <button
                    type="button"
                    className="student-btn student-btn-success"
                    onClick={() => navigate(attendanceUrl(batch))}
                  >
                    <i className="fas fa-calendar-check" /> View Attendance
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export function StudentSessions() {
  const [sessions, setSessions] = useState([])
  const [loading, setLoading] = useState(true)
  const [doubtModal, setDoubtModal] = useState(null)
  const [doubtText, setDoubtText] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [actionLoading, setActionLoading] = useState(null)
  const params = new URLSearchParams(window.location.search)
  const batchId = params.get('batch_id')
  const courseId = params.get('course_id')

  const load = () => {
    setLoading(true)
    const query = batchId ? `?batch_id=${batchId}` : courseId ? `?course_id=${courseId}` : ''
    api.get(`/sessions/student/${query}`)
      .then(r => setSessions(r.data.results || r.data || []))
      .finally(() => setLoading(false))
  }

  useEffect(() => { load() }, [batchId, courseId])

  const handleMarkComplete = async (session) => {
    if (!window.confirm(`Mark Session ${session.session_number}: "${session.title}" as completed?`)) return
    setActionLoading(session.id)
    try {
      await api.post('/sessions/student-complete/', { session_id: session.id })
      toast.success('Session marked as completed!')
      setSessions(prev => prev.map(item =>
        item.id === session.id
          ? {
              ...item,
              student_status: 'completed',
              staff_completed: true,
              has_response: false,
              completed_date: item.completed_date || new Date().toISOString(),
              student_confirmed_at: new Date().toISOString(),
            }
          : item
      ))
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to mark completed')
    } finally { setActionLoading(null) }
  }

  const handleRaiseDoubt = async () => {
    if (!doubtText.trim()) return toast.error('Please describe your doubt')
    setSubmitting(true)
    try {
      await api.post('/sessions/student-doubt/', { session_id: doubtModal.id, doubt_text: doubtText })
      toast.success('Doubt raised! Your trainer has been notified.')
      setSessions(prev => prev.map(item =>
        item.id === doubtModal.id
          ? {
              ...item,
              student_status: 'doubt',
              has_response: false,
              doubt_response: null,
            }
          : item
      ))
      setDoubtModal(null)
      setDoubtText('')
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to raise doubt')
    } finally { setSubmitting(false) }
  }

  const completedCount = sessions.filter(s => s.student_status === 'completed').length
  const pct = sessions.length ? Math.round((completedCount / sessions.length) * 100) : 0

  if (loading) return <div className="student-root"><StudentStyles /><StudentSpin /></div>

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="📋 My Sessions" sub="Track your course progress and confirm completed sessions" />
      {sessions.length > 0 && (
        <div className="student-card" style={{ marginBottom: 20 }}>
          <div style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
              <span style={{ fontWeight: 600 }}>Course Progress</span>
              <span style={{ fontWeight: 700, color: T.sage }}>{pct}% ({completedCount}/{sessions.length})</span>
            </div>
            <div style={{ height: 8, background: '#e9ecef', borderRadius: 4, overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${pct}%`, background: `linear-gradient(90deg, ${T.sage}, ${T.teal})`, borderRadius: 4 }} />
            </div>
          </div>
        </div>
      )}
      {sessions.length === 0 ? (
        <div className="student-card"><StudentEmpty msg="No sessions available yet" icon="fa-list" /></div>
      ) : (
        sessions.map((s) => {
          const isCompleted = s.student_status === 'completed'
          const isDoubt = s.student_status === 'doubt'
          const hasResponse = s.has_response === true
          const canTakeAction = s.staff_completed && !isCompleted && !isDoubt && !hasResponse
          let statusText = '', statusVariant = ''
          if (isCompleted) { statusText = 'Completed'; statusVariant = 'success' }
          else if (isDoubt) { statusText = 'Doubt Raised'; statusVariant = 'warning' }
          else if (hasResponse || canTakeAction) { statusText = 'Ready to Confirm'; statusVariant = 'info' }
          else { statusText = 'Waiting for Trainer'; statusVariant = 'default' }
          return (
            <div key={s.id} className="student-session-card" style={{ borderLeft: `4px solid ${isCompleted ? T.sage : isDoubt ? T.amber : canTakeAction ? T.teal : T.slateLight}` }}>
              <div style={{ display: 'flex', gap: 14 }}>
                <div style={{ width: 44, height: 44, borderRadius: '50%', background: isCompleted ? T.sage : isDoubt ? T.amber : canTakeAction ? T.teal : '#e9ecef', color: isCompleted || canTakeAction ? '#fff' : isDoubt ? T.navy : T.slate, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: 16 }}>
                  {isCompleted ? <i className="fas fa-check" /> : s.session_number}
                </div>
                <div style={{ flex: 1 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                    <div><h6 style={{ margin: 0, fontWeight: 700, fontSize: 15 }}>{s.title || `Session ${s.session_number}`}</h6></div>
                    <StudentBadge text={statusText} variant={statusVariant} />
                  </div>
                  {hasResponse && s.doubt_response && !isCompleted && (
                    <div className="student-alert-info" style={{ marginTop: 12 }}>
                      <strong>Trainer's Response:</strong> {s.doubt_response}
                      <div style={{ marginTop: 10 }}><button className="student-btn student-btn-sm student-btn-success" onClick={() => handleMarkComplete(s)} disabled={actionLoading === s.id}>{actionLoading === s.id ? 'Processing...' : '✅ Mark as Completed'}</button></div>
                    </div>
                  )}
                  {canTakeAction && !hasResponse && (
                    <div style={{ display: 'flex', gap: 10, marginTop: 14 }}>
                      <button className="student-btn student-btn-sm student-btn-success" onClick={() => handleMarkComplete(s)} disabled={actionLoading === s.id}>{actionLoading === s.id ? 'Processing...' : '✅ Mark as Completed'}</button>
                      <button className="student-btn student-btn-sm student-btn-primary" onClick={() => { setDoubtModal(s); setDoubtText('') }}>❓ Have a Doubt</button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )
        })
      )}
      {doubtModal && (
        <StudentModal open onClose={() => { setDoubtModal(null); setDoubtText('') }} title="❓ Raise a Doubt" size="md">
          <div className="student-alert-info" style={{ marginBottom: 16 }}>Session {doubtModal.session_number}: {doubtModal.title}</div>
          <textarea className="student-input" rows={4} placeholder="Describe your doubt..." value={doubtText} onChange={e => setDoubtText(e.target.value)} />
          <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end', marginTop: 16 }}>
            <button className="student-btn student-btn-ghost" onClick={() => { setDoubtModal(null); setDoubtText('') }}>Cancel</button>
            <button className="student-btn student-btn-primary" onClick={handleRaiseDoubt} disabled={submitting || !doubtText.trim()}>{submitting ? 'Submitting...' : 'Submit Doubt'}</button>
          </div>
        </StudentModal>
      )}
    </div>
  )
}

// ── STUDENT NOTIFICATIONS ─────────────────────────────────────────────────
export function StudentNotifications() {
  const [notifications, setNotifications] = useState([])
  const [loading, setLoading] = useState(true)
  const navigate = useNavigate()
  const getTargetPath = (item) => {
    const paths = {
      announcement: '/student/announcements',
      leave_alert: '/student/attendance',
      session_completed: '/student/sessions',
      doubt_raised: '/student/sessions',
      doubt_resolved: '/student/sessions',
      quiz_result: '/student/quiz',
      support: '/student/support',
      leave_application: '/student/leave',
    }
    return paths[item.type] || '/student'
  }

  const load = () => {
    setLoading(true)
    api.get('/notifications/').then(async r => {
      const data = r.data || []
      setNotifications(data.map(n => ({ ...n, is_read: true })))
      if (data.some(n => !n.is_read)) {
        api.post('/notifications/read-all/')
        window.dispatchEvent(new Event('iie:notifications-read'))
      }
    }).finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [])

  const markRead = async (id) => {
    await api.post(`/notifications/${id}/read/`)
    setNotifications(prev => prev.map(n => n.id === id ? { ...n, is_read: true } : n))
  }

  const unread = notifications.filter(n => !n.is_read).length

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="🔔 Notifications" sub="Updates from your trainer" btn={unread > 0 && <StudentBadge text={`${unread} new`} variant="danger" />} />
      <div className="student-card">
        {loading ? <StudentSpin /> : notifications.length === 0 ? <StudentEmpty msg="No notifications yet" icon="fa-bell-slash" /> : (
          <div style={{ padding: '0 22px 22px 22px' }}>
            {notifications.map(n => (
              <div key={n.id} onClick={() => navigate(getTargetPath(n))} style={{ padding: 16, marginBottom: 12, background: n.is_read ? '#fff' : '#f0f7ff', border: `1px solid ${n.is_read ? T.border : T.teal}`, borderRadius: 12, cursor: 'pointer' }}>
                <div style={{ display: 'flex', gap: 14 }}>
                  <div style={{ width: 40, height: 40, borderRadius: '50%', background: `${T.teal}15`, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><i className="fas fa-bell" style={{ color: T.teal }} /></div>
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}><strong>{n.title}</strong><small style={{ color: T.slate }}>{n.created_at}</small></div>
                    <p style={{ margin: '4px 0 0', fontSize: 13 }}>{n.message}</p>
                    <small style={{ color: T.teal, marginTop: 8, display: 'block', fontWeight: 700 }}>Click to open</small>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

// ── STUDENT LEAVE ─────────────────────────────────────────────────────────
export function StudentLeave() {
  const [leaves, setLeaves] = useState([])
  const [loading, setLoading] = useState(true)
  const [showForm, setShowForm] = useState(false)

  const load = () => {
    setLoading(true)
    api.get('/student-leave/').then(r => setLeaves(r.data.results || r.data || [])).finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [])

  const pendingCount = leaves.filter(l => l.status === 'pending').length
  const approvedCount = leaves.filter(l => l.status === 'approved').length
  const rejectedCount = leaves.filter(l => l.status === 'rejected').length

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="📋 Leave Applications" sub="Apply for leave and track your requests" btn={<button className="student-btn student-btn-primary" onClick={() => setShowForm(true)}><i className="fas fa-plus" /> Apply Leave</button>} />
      <div className="student-stat-grid">
        <div className="student-stat-card" style={{ background: '#fef5e4', border: 'none' }}><div className="student-stat-icon" style={{ background: 'rgba(244,169,64,0.1)', color: T.amber }}><i className="fas fa-clock" /></div><div><div className="student-stat-value">{pendingCount}</div><div className="student-stat-label">Pending</div></div></div>
        <div className="student-stat-card" style={{ background: '#e8f8f0', border: 'none' }}><div className="student-stat-icon" style={{ background: 'rgba(76,175,129,0.1)', color: T.sage }}><i className="fas fa-check-circle" /></div><div><div className="student-stat-value">{approvedCount}</div><div className="student-stat-label">Approved</div></div></div>
        <div className="student-stat-card" style={{ background: '#fdeaec', border: 'none' }}><div className="student-stat-icon" style={{ background: 'rgba(232,72,85,0.1)', color: T.rose }}><i className="fas fa-times-circle" /></div><div><div className="student-stat-value">{rejectedCount}</div><div className="student-stat-label">Rejected</div></div></div>
      </div>
      <div className="student-card">
        <StudentSectionHeader title="My Leave History" count={leaves.length} />
        {loading ? <StudentSpin /> : leaves.length === 0 ? <StudentEmpty msg="No leave applications yet" icon="fa-calendar-alt" /> : (
          <div style={{ overflowX: 'auto' }}>
            <table className="student-table">
              <thead><tr><th>Type</th><th>From</th><th>To</th><th>Days</th><th>Reason</th><th>Status</th><th>Staff Remarks</th></tr></thead>
              <tbody>
                {leaves.map(l => (
                  <tr key={l.id}>
                    <td>{l.leave_type}</td><td>{l.start_date}</td><td>{l.end_date}</td><td>{l.number_of_days || l.no_of_days}</td>
                    <td style={{ maxWidth: 200 }}>{l.reason}</td>
                    <td><StudentBadge text={l.status} variant={l.status === 'approved' ? 'success' : l.status === 'rejected' ? 'danger' : 'pending'} /></td>
                    <td style={{ fontSize: 12 }}>{l.staff_remarks || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {showForm && <StudentLeaveForm onClose={() => setShowForm(false)} onSaved={() => { setShowForm(false); load() }} />}
    </div>
  )
}

function StudentLeaveForm({ onClose, onSaved }) {
  const [form, setForm] = useState({ start_date: '', end_date: '', leave_type: 'casual', reason: '' })
  const [saving, setSaving] = useState(false)
  const [calculatedDays, setCalculatedDays] = useState(0)

  useEffect(() => {
    if (form.start_date && form.end_date) {
      const start = new Date(form.start_date), end = new Date(form.end_date)
      setCalculatedDays(Math.ceil(Math.abs(end - start) / (1000 * 60 * 60 * 24)) + 1)
    }
  }, [form.start_date, form.end_date])

  const save = async e => {
    e.preventDefault()
    if (!form.start_date || !form.end_date || !form.reason.trim()) return toast.error('Please fill all required fields')
    setSaving(true)
    try {
      await api.post('/student-leave/', { ...form, number_of_days: calculatedDays })
      toast.success('Leave application submitted!')
      onSaved()
    } catch { toast.error('Failed to submit') }
    finally { setSaving(false) }
  }

  const today = new Date().toISOString().split('T')[0]

  return (
    <StudentModal open onClose={onClose} title="Apply for Leave" size="md">
      <form onSubmit={save}>
        <div className="student-fg"><label className="student-label">Leave Type *</label><select className="student-select" value={form.leave_type} onChange={e => setForm(p => ({ ...p, leave_type: e.target.value }))} required><option value="sick">Sick Leave</option><option value="casual">Casual Leave</option><option value="emergency">Emergency Leave</option><option value="personal">Personal Leave</option><option value="other">Other</option></select></div>
        <div className="student-row-grid-2"><div className="student-fg"><label className="student-label">From Date *</label><input className="student-input" type="date" value={form.start_date} min={today} onChange={e => setForm(p => ({ ...p, start_date: e.target.value }))} required /></div><div className="student-fg"><label className="student-label">To Date *</label><input className="student-input" type="date" value={form.end_date} min={form.start_date || today} onChange={e => setForm(p => ({ ...p, end_date: e.target.value }))} required /></div></div>
        <div className="student-fg"><label className="student-label">Number of Days</label><input className="student-input" type="number" value={calculatedDays} readOnly style={{ background: '#f8f9fa' }} /></div>
        <div className="student-fg"><label className="student-label">Reason *</label><textarea className="student-input" rows={3} value={form.reason} onChange={e => setForm(p => ({ ...p, reason: e.target.value }))} placeholder="Please provide a detailed reason..." required /></div>
        {/* Contact Info removed per UI change request */}
        <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end' }}><button type="button" className="student-btn student-btn-ghost" onClick={onClose}>Cancel</button><button type="submit" className="student-btn student-btn-primary" disabled={saving}>{saving ? 'Submitting...' : 'Submit Leave'}</button></div>
      </form>
    </StudentModal>
  )
}

// ── StudentMaterials ────────────────────────────────────────────────────────
const getMaterialFileName = (material, response) => {
  const disposition = response?.headers?.['content-disposition'] || ''
  const match = disposition.match(/filename\*?=(?:UTF-8''|")?([^";]+)/i)
  if (match?.[1]) return decodeURIComponent(match[1].replace(/"/g, ''))
  return decodeURIComponent(String(material?.file || material?.title || 'material').split('?')[0].split('/').pop() || 'material')
}

const getMaterialType = (name, contentType = '') => {
  const lowerName = String(name || '').toLowerCase()
  const lowerType = String(contentType || '').toLowerCase()
  if (lowerType.includes('pdf') || lowerName.endsWith('.pdf')) return 'pdf'
  if (lowerType.includes('zip') || lowerName.endsWith('.zip')) return 'zip'
  if (lowerType.includes('wordprocessingml') || lowerType.includes('presentationml') || /\.(docx?|pptx?)$/.test(lowerName)) return 'document'
  if (lowerType.includes('spreadsheet') || lowerType.includes('excel') || /\.(xlsx?|csv)$/.test(lowerName)) return 'sheet'
  if (lowerType.startsWith('text/') || /\.(txt|csv|md|json|html|css|js|ts|tsx|jsx|py|java|sql|xml|yaml|yml|c|cpp|cs|php|go|rb|sh)$/.test(lowerName)) return 'text'
  if (lowerType.startsWith('image/') || /\.(png|jpe?g|webp|gif)$/.test(lowerName)) return 'image'
  return 'unknown'
}

const excelColumnLabel = index => {
  let label = ''
  let current = index + 1
  while (current > 0) {
    const remainder = (current - 1) % 26
    label = String.fromCharCode(65 + remainder) + label
    current = Math.floor((current - 1) / 26)
  }
  return label
}

const parseSheetRows = data => {
  const workbook = XLSX.read(data, { type: 'array', cellNF: true, cellText: true })
  const sheets = workbook.SheetNames.slice(0, 25).map(sheetName => {
    const worksheet = workbook.Sheets[sheetName]
    const range = XLSX.utils.decode_range(worksheet?.['!ref'] || 'A1')
    const lastRow = Math.min(range.e.r, range.s.r + 499)
    const lastColumn = Math.min(range.e.c, range.s.c + 59)
    const mergeStarts = new Map()
    const coveredCells = new Set()

    ;(worksheet?.['!merges'] || []).forEach(merge => {
      if (merge.s.r > lastRow || merge.s.c > lastColumn) return
      const rowSpan = Math.min(merge.e.r, lastRow) - merge.s.r + 1
      const colSpan = Math.min(merge.e.c, lastColumn) - merge.s.c + 1
      mergeStarts.set(`${merge.s.r}:${merge.s.c}`, { rowSpan, colSpan })
      for (let row = merge.s.r; row <= Math.min(merge.e.r, lastRow); row += 1) {
        for (let col = merge.s.c; col <= Math.min(merge.e.c, lastColumn); col += 1) {
          if (row !== merge.s.r || col !== merge.s.c) coveredCells.add(`${row}:${col}`)
        }
      }
    })

    const rows = []
    for (let row = range.s.r; row <= lastRow; row += 1) {
      const cells = []
      for (let col = range.s.c; col <= lastColumn; col += 1) {
        const key = `${row}:${col}`
        if (coveredCells.has(key)) {
          cells.push({ skip: true })
          continue
        }
        const cell = worksheet?.[XLSX.utils.encode_cell({ r: row, c: col })]
        const merge = mergeStarts.get(key)
        cells.push({
          address: XLSX.utils.encode_cell({ r: row, c: col }),
          value: cell?.w ?? (cell?.v == null ? '' : String(cell.v)),
          formula: cell?.f ? `=${cell.f}` : '',
          isNumber: cell?.t === 'n',
          rowSpan: merge?.rowSpan || 1,
          colSpan: merge?.colSpan || 1,
        })
      }
      rows.push({ rowNumber: row + 1, cells })
    }
    return { sheetName, rows, startColumn: range.s.c, columnCount: lastColumn - range.s.c + 1 }
  })
  return { sheets }
}

function PdfCanvasViewer({ pdfData }) {
  const pagesRef = useRef(null)
  const [rendering, setRendering] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const canvases = []

    const renderPdf = async () => {
      if (!pdfData || !pagesRef.current) return

      setRendering(true)
      setError('')
      pagesRef.current.innerHTML = ''

      try {
        const loadingTask = pdfjsLib.getDocument({ data: new Uint8Array(pdfData.slice(0)) })
        const pdf = await loadingTask.promise

        for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber += 1) {
          if (cancelled) break
          const page = await pdf.getPage(pageNumber)
          const viewport = page.getViewport({ scale: 1.35 })
          const canvas = document.createElement('canvas')
          const context = canvas.getContext('2d')

          canvas.width = viewport.width
          canvas.height = viewport.height
          canvas.style.width = '100%'
          canvas.style.height = 'auto'
          canvas.style.display = 'block'
          canvas.style.margin = '0 auto 18px'
          canvas.style.borderRadius = '10px'
          canvas.style.background = '#fff'
          canvas.style.boxShadow = '0 10px 30px rgba(15,27,45,.16)'
          canvases.push(canvas)
          pagesRef.current?.appendChild(canvas)

          await page.render({ canvasContext: context, viewport }).promise
        }
      } catch {
        if (!cancelled) setError('This PDF cannot be opened inside the app right now.')
      } finally {
        if (!cancelled) setRendering(false)
      }
    }

    renderPdf()

    return () => {
      cancelled = true
      canvases.forEach(canvas => canvas.remove())
    }
  }, [pdfData])

  return (
    <div>
      {rendering && (
        <div style={{ display: 'grid', placeItems: 'center', minHeight: 240 }}>
          <StudentSpin />
          <div style={{ color: T.slate, fontWeight: 800, marginTop: 10 }}>Opening PDF inside app...</div>
        </div>
      )}
      {error && (
        <div style={{ textAlign: 'center', padding: 36, color: T.rose, fontWeight: 800 }}>
          <i className="fas fa-circle-exclamation" style={{ marginRight: 8 }} />
          {error}
        </div>
      )}
      <div ref={pagesRef} style={{ display: rendering || error ? 'none' : 'block' }} />
    </div>
  )
}

function SheetPreview({ sheet }) {
  const [activeSheet, setActiveSheet] = useState(0)
  const [selectedCell, setSelectedCell] = useState(null)
  const sheets = sheet?.sheets || []
  const selectedSheet = sheets[activeSheet]
  if (!selectedSheet?.rows?.length) {
    return <StudentEmpty msg="No spreadsheet rows available to preview" icon="fa-table" />
  }

  return (
    <div style={{ overflow: 'auto', maxHeight: 'calc(100vh - 230px)' }}>
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, overflowX: 'auto', paddingBottom: 2 }}>
        {sheets.map((item, index) => (
          <button key={item.sheetName} type="button" className={`student-btn student-btn-sm ${index === activeSheet ? 'student-btn-primary' : 'student-btn-ghost'}`} onClick={() => { setActiveSheet(index); setSelectedCell(null) }} style={{ whiteSpace: 'nowrap' }}>
            {item.sheetName}
          </button>
        ))}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '72px minmax(0, 1fr)', alignItems: 'center', minWidth: 720, marginBottom: 12, border: `1px solid ${T.border}`, borderRadius: 8, overflow: 'hidden', background: '#fff' }}>
        <div style={{ padding: '9px 10px', borderRight: `1px solid ${T.border}`, color: T.primary, fontSize: 12, fontWeight: 900, textAlign: 'center' }}>{selectedCell?.address || 'Cell'}</div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, minWidth: 0, padding: '8px 12px' }}>
          <span style={{ color: T.primary, fontWeight: 900, fontStyle: 'italic' }}>fx</span>
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontFamily: 'Consolas, monospace', fontSize: 12, color: selectedCell?.formula ? T.navy : T.slate }}>
            {selectedCell ? (selectedCell.formula || selectedCell.value || 'Empty cell') : 'Select a cell to view its value or formula'}
          </span>
        </div>
      </div>
      <table className="student-table" style={{ minWidth: Math.max(720, selectedSheet.columnCount * 112) }}>
        <thead>
          <tr>
            <th style={{ width: 54, textAlign: 'center', position: 'sticky', left: 0, zIndex: 3 }}>#</th>
            {Array.from({ length: selectedSheet.columnCount }, (_, index) => (
              <th key={index} style={{ minWidth: 110, textAlign: 'center' }}>{excelColumnLabel(selectedSheet.startColumn + index)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {selectedSheet.rows.map((row, rowIndex) => (
            <tr key={row.rowNumber}>
              <td style={{ width: 54, textAlign: 'center', fontWeight: 800, color: T.slate, background: '#f5f3ff', position: 'sticky', left: 0, zIndex: 2 }}>{row.rowNumber}</td>
              {row.cells.map((cell, cellIndex) => cell.skip ? null : (
                <td key={cellIndex} rowSpan={cell.rowSpan} colSpan={cell.colSpan} onClick={() => setSelectedCell(cell)} title={cell.formula || cell.value || 'Empty cell'} style={{ minWidth: 110, fontWeight: rowIndex === 0 ? 800 : 500, textAlign: cell.isNumber ? 'right' : 'left', background: selectedCell?.address === cell.address ? '#e9ddff' : (rowIndex === 0 ? '#fbfaff' : undefined), outline: selectedCell?.address === cell.address ? `2px solid ${T.primary}` : 'none', outlineOffset: -2, cursor: 'cell' }}>
                  {cell.value || ''}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function StudentMaterialViewer({ viewer, onClose, onOpenZipEntry, onBackToZip }) {
  const shellRef = useRef(null)
  const [fullscreen, setFullscreen] = useState(false)

  useEffect(() => {
    const onFullscreenChange = () => setFullscreen(document.fullscreenElement === shellRef.current)
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange)
  }, [])

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen()
      } else {
        await shellRef.current?.requestFullscreen()
      }
    } catch {
      toast.error('Fullscreen is not available in this browser.')
    }
  }

  const handleBackToZip = (event) => {
    event?.preventDefault()
    event?.stopPropagation()
    onBackToZip?.()
    requestAnimationFrame(() => {
      shellRef.current?.querySelector?.('[data-material-viewer-body]')?.scrollTo?.({ top: 0 })
    })
  }

  const title = viewer?.entry?.name || viewer?.material?.title || 'Study Material'
  const icon = viewer?.type === 'zip' ? 'fa-file-zipper' : viewer?.type === 'sheet' ? 'fa-table' : viewer?.type === 'text' ? 'fa-file-lines' : viewer?.type === 'image' ? 'fa-image' : viewer?.type === 'html' ? 'fa-file-word' : 'fa-file-pdf'
  const canBackToZip = Boolean(viewer?.entry && viewer?.zipEntries?.length)

  return (
    <StudentModal open onClose={onClose} title={title} size="xl">
      <div
        ref={shellRef}
        onContextMenu={e => e.preventDefault()}
        style={{
          display: 'grid',
          gap: 14,
          background: fullscreen ? '#f7f4ff' : 'transparent',
          padding: fullscreen ? 18 : 0,
          height: fullscreen ? '100vh' : 'auto',
          overflow: fullscreen ? 'hidden' : 'visible',
        }}
      >
        <div style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
          padding: '12px 14px',
          borderRadius: 14,
          background: 'linear-gradient(135deg, rgba(85,35,210,.10), rgba(244,169,64,.12))',
          border: `1px solid ${T.border}`,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
            {canBackToZip && (
              <button
                type="button"
                className="student-btn student-btn-sm student-btn-ghost"
                onMouseDown={e => e.stopPropagation()}
                onClick={handleBackToZip}
                title="Back to ZIP files"
                style={{ flex: '0 0 auto', minWidth: 38, width: 38, height: 38, padding: 0 }}
              >
                <i className="fas fa-arrow-left" />
              </button>
            )}
            <div style={{
              width: 42,
              height: 42,
              borderRadius: 12,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: T.navy,
              color: '#fff',
              flex: '0 0 auto',
            }}>
              <i className={`fas ${icon}`} />
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 900, color: T.navy, overflowWrap: 'anywhere' }}>{title}</div>
              <div style={{ fontSize: 12, color: T.slate, marginTop: 3 }}>
                {canBackToZip ? 'Viewing file from ZIP. Use back arrow to return to files.' : 'Internal viewer only. Download option is disabled.'}
              </div>
            </div>
          </div>
          <button type="button" className="student-btn student-btn-sm student-btn-ghost" onClick={toggleFullscreen} title="Maximize">
            <i className={`fas ${fullscreen ? 'fa-compress' : 'fa-expand'}`} />
          </button>
        </div>

        <div style={{
          position: 'relative',
          height: fullscreen ? 'calc(100vh - 116px)' : '70vh',
          overflow: 'auto',
          padding: 12,
          borderRadius: 16,
          background: '#f7f4ff',
          border: `1px solid ${T.border}`,
        }} data-material-viewer-body>
          {canBackToZip && (
            <div style={{
              position: 'sticky',
              top: 0,
              zIndex: 6,
              display: 'flex',
              justifyContent: 'flex-start',
              paddingBottom: 10,
              background: 'linear-gradient(180deg, #f7f4ff 70%, rgba(247,244,255,0))',
            }}>
              <button
                type="button"
                className="student-btn student-btn-sm student-btn-primary"
                onMouseDown={e => e.stopPropagation()}
                onClick={handleBackToZip}
              >
                <i className="fas fa-arrow-left" /> Back to files
              </button>
            </div>
          )}
          {viewer?.type === 'pdf' && <PdfCanvasViewer pdfData={viewer.data} />}
          {viewer?.type === 'text' && (
            <pre style={{ margin: 0, whiteSpace: 'pre-wrap', fontFamily: 'Consolas, monospace', lineHeight: 1.55, color: T.navy }}>
              {viewer.text || 'No text preview available.'}
            </pre>
          )}
          {viewer?.type === 'sheet' && <SheetPreview sheet={viewer.sheet} />}
          {viewer?.type === 'image' && (
            <img src={viewer.url} alt="" style={{ display: 'block', maxWidth: '100%', margin: '0 auto', borderRadius: 12 }} />
          )}
          {viewer?.type === 'html' && (
            <iframe
              title={title}
              srcDoc={viewer.html}
              sandbox=""
              style={{ display: 'block', width: '100%', height: '100%', minHeight: 560, border: 0, background: '#f8f7ff' }}
            />
          )}
          {viewer?.type === 'zip' && (
            <div style={{ display: 'grid', gap: 10 }}>
              {viewer.entries?.length ? viewer.entries.map(entry => (
                <button
                  type="button"
                  key={entry.path}
                  className="student-btn student-btn-ghost"
                  onClick={() => onOpenZipEntry(entry)}
                  style={{ justifyContent: 'flex-start', width: '100%', textAlign: 'left' }}
                >
                  <i className={`fas ${entry.file_type === 'pdf' ? 'fa-file-pdf' : entry.file_type === 'image' ? 'fa-image' : entry.file_type === 'sheet' ? 'fa-file-excel' : entry.file_type === 'document' ? 'fa-file-word' : entry.file_type === 'text' ? 'fa-file-code' : 'fa-file'}`} />
                  <span style={{ overflowWrap: 'anywhere' }}>{entry.name || entry.path}</span>
                </button>
              )) : <StudentEmpty msg="No readable files found inside this ZIP" icon="fa-file-zipper" />}
            </div>
          )}
          {viewer?.type === 'unknown' && <StudentEmpty msg="This file type cannot be previewed inside the web app yet." icon="fa-file-circle-question" />}
        </div>
      </div>
    </StudentModal>
  )
}

export function StudentMaterials() {
  const [materials, setMaterials] = useState([])
  const [loading, setLoading] = useState(true)
  const [openingId, setOpeningId] = useState(null)
  const [viewer, setViewer] = useState(null)

  useEffect(() => { api.get('/materials/').then(r => setMaterials(r.data.results || r.data)).finally(() => setLoading(false)) }, [])

  const fileIcon = url => {
    if (!url) return 'fa-file-alt'
    if (url.includes('.pdf')) return 'fa-file-pdf'
    if (url.includes('.zip')) return 'fa-file-zipper'
    if (url.includes('.xls')) return 'fa-file-excel'
    if (url.includes('.txt')) return 'fa-file-lines'
    if (url.includes('.doc')) return 'fa-file-word'
    return 'fa-file-alt'
  }

  const buildViewerFromResponse = (material, response, entry = null) => {
    const fileName = entry?.name || getMaterialFileName(material, response)
    const type = getMaterialType(fileName, response.headers?.['content-type'])
    const data = response.data

    if (type === 'pdf') return { type, material, entry, data }
    if (type === 'text') return { type, material, entry, text: new TextDecoder().decode(data).slice(0, 50000) }
    if (type === 'sheet') return { type, material, entry, sheet: parseSheetRows(data) }
    if (type === 'image') {
      const blob = new Blob([data], { type: response.headers?.['content-type'] || 'image/*' })
      return { type, material, entry, url: URL.createObjectURL(blob) }
    }
    return { type, material, entry }
  }

  const showViewer = (nextViewer) => {
    setViewer(current => {
      if (current?.url && current.url !== nextViewer?.url) {
        URL.revokeObjectURL(current.url)
      }
      return nextViewer
    })
  }

  const openMaterial = async (material) => {
    try {
      setOpeningId(material.id)
      const candidateName = String(material.file || material.title || '').toLowerCase()
      if (candidateName.endsWith('.zip')) {
        const zipRes = await api.get(`/materials/${material.id}/zip-entries/`)
        showViewer({
          type: 'zip',
          material,
          entries: zipRes.data?.entries || [],
        })
        return
      }

      if (/\.(docx?|pptx?)$/.test(candidateName)) {
        const previewRes = await api.get(`/materials/${material.id}/preview/`, {
          headers: { Accept: 'text/html' },
          responseType: 'text',
        })
        showViewer({ type: 'html', material, html: previewRes.data })
        return
      }

      if (/\.(xlsx|xlsm)$/.test(candidateName)) {
        const previewRes = await api.get(`/materials/${material.id}/preview/`, {
          headers: { Accept: 'text/html' },
          responseType: 'text',
        })
        if (previewRes.headers?.['x-workbook-preview'] === 'visual') {
          showViewer({ type: 'html', material, html: previewRes.data })
          return
        }
      }

      const res = await api.get(`/materials/${material.id}/download/`, { responseType: 'arraybuffer' })
      const nextViewer = buildViewerFromResponse(material, res)
      if (nextViewer.type === 'zip') {
        const zipRes = await api.get(`/materials/${material.id}/zip-entries/`)
        showViewer({
          type: 'zip',
          material,
          entries: zipRes.data?.entries || [],
        })
        return
      }
      if (nextViewer.type === 'unknown') {
        try {
          const zipRes = await api.get(`/materials/${material.id}/zip-entries/`)
          showViewer({
            type: 'zip',
            material,
            entries: zipRes.data?.entries || [],
          })
          return
        } catch {
          // Not a ZIP-backed material; keep the unsupported preview.
        }
      }
      showViewer(nextViewer)
    } catch (err) {
      const data = err.response?.data
      if (data instanceof ArrayBuffer) {
        try {
          const parsed = JSON.parse(new TextDecoder().decode(data))
          toast.error(parsed.error || parsed.detail || 'Unable to download material')
          return
        } catch {
          // Fall through to the generic message below.
        }
      }
      toast.error(err.response?.data?.error || err.response?.data?.detail || err.message || 'Unable to open material')
    } finally {
      setOpeningId(null)
    }
  }

  const openZipEntry = async (entry) => {
    if (!viewer?.material) return
    try {
      setOpeningId(viewer.material.id)
      if (entry.file_type === 'document') {
        const response = await api.get(`/materials/${viewer.material.id}/zip-file/`, {
          params: { path: entry.path },
          headers: { Accept: 'text/html' },
          responseType: 'text',
        })
        showViewer({
          type: 'html',
          material: viewer.material,
          entry,
          html: response.data,
          zipEntries: viewer.entries || viewer.zipEntries || [],
          zipTitle: viewer.material?.title || 'ZIP Material',
        })
        return
      }
      const response = await api.get(`/materials/${viewer.material.id}/zip-file/`, {
        params: { path: entry.path, raw: entry.file_type === 'text' || entry.file_type === 'sheet' ? '1' : undefined },
        responseType: 'arraybuffer',
      })
      const nextViewer = buildViewerFromResponse(viewer.material, response, entry)
      showViewer({
        ...nextViewer,
        zipEntries: viewer.entries || viewer.zipEntries || [],
        zipTitle: viewer.material?.title || 'ZIP Material',
      })
    } catch (err) {
      toast.error(err.response?.data?.error || err.response?.data?.detail || 'Unable to open this ZIP file')
    } finally {
      setOpeningId(null)
    }
  }

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="📚 Study Materials" sub="Materials shared with your batch" />
      <div className="student-card">
        <StudentSectionHeader title="Materials" count={materials.length} />
        {loading ? <StudentSpin /> : materials.length === 0 ? <StudentEmpty msg="No materials available yet" icon="fa-folder-open" /> : (
          <div style={{ overflowX: 'auto' }}>
            <table className="student-table" style={{ tableLayout: 'fixed', width: '880px', maxWidth: '100%' }}>
              <colgroup>
                <col style={{ width: '330px' }} />
                <col style={{ width: '180px' }} />
                <col style={{ width: '130px' }} />
                <col style={{ width: '180px' }} />
              </colgroup>
              <thead><tr><th>Title</th><th>Mentor</th><th>Assigned Date</th><th style={{ textAlign: 'right' }}>View</th></tr></thead>
              <tbody>
                {materials.map(m => (
                  <tr key={m.id}>
                    <td><div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}><div style={{ width: 36, height: 36, borderRadius: 8, background: `linear-gradient(135deg, ${T.amber}, ${T.rose})`, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', flex: '0 0 auto' }}><i className={`fas ${fileIcon(m.file)}`} /></div><span style={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{m.title}</span></div></td>
                    <td style={{ fontSize: 12 }}>{m.uploaded_by_name || '—'}</td>
                    <td style={{ fontSize: 12 }}>{(m.material_assigned_at || m.uploaded_at) ? new Date(m.material_assigned_at || m.uploaded_at).toLocaleDateString('en-IN') : '—'}</td>
                    <td style={{ textAlign: 'right' }}>
                      <button type="button" onClick={() => openMaterial(m)} className="student-btn student-btn-sm student-btn-primary" disabled={openingId === m.id}>
                        <i className={`fas ${openingId === m.id ? 'fa-spinner fa-spin' : 'fa-eye'}`} /> {openingId === m.id ? 'Opening...' : 'View'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {viewer && (
        <StudentMaterialViewer
          viewer={viewer}
          onOpenZipEntry={openZipEntry}
          onBackToZip={() => {
            showViewer({
              type: 'zip',
              material: viewer.material,
              entries: viewer.zipEntries || [],
            })
          }}
          onClose={() => {
            if (viewer.url) URL.revokeObjectURL(viewer.url)
            setViewer(null)
          }}
        />
      )}
    </div>
  )
}

// ── StudentSupport ──────────────────────────────────────────────────────────
export function StudentSupport() {
  const [requests, setRequests] = useState([])
  const [showForm, setShowForm] = useState(false)
  const [message, setMessage] = useState('')
  const [saving, setSaving] = useState(false)
  const [loading, setLoading] = useState(true)

  const load = () => { setLoading(true); api.get('/student-support/').then(r => setRequests(r.data.results || r.data)).finally(() => setLoading(false)) }
  useEffect(() => { load() }, [])

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="🎧 Support Request" sub="Get help from admin" btn={<button className="student-btn student-btn-primary" onClick={() => setShowForm(true)}><i className="fas fa-plus" /> New Request</button>} />
      <div className="student-card">
        <StudentSectionHeader title="My Support Requests" count={requests.length} />
        {loading ? <StudentSpin /> : requests.length === 0 ? <StudentEmpty msg="No support requests yet" icon="fa-headset" /> : (
          <div style={{ overflowX: 'auto' }}>
            <table className="student-table">
              <thead><tr><th>Message</th><th>Status</th><th>Date</th></tr></thead>
              <tbody>
                {requests.map(r => (
                  <tr key={r.id}>
                    <td style={{ maxWidth: 400 }}>{r.message}</td>
                    <td><StudentBadge text={r.status?.replace('_', ' ')} variant={r.status === 'resolved' ? 'success' : r.status === 'in_progress' ? 'info' : 'pending'} /></td>
                    <td style={{ fontSize: 12 }}>{r.created_at ? new Date(r.created_at).toLocaleDateString('en-IN') : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {showForm && (
        <StudentModal open onClose={() => setShowForm(false)} title="New Support Request" size="md">
          <div className="student-fg"><label className="student-label">Message / Issue *</label><textarea className="student-input" rows={5} value={message} onChange={e => setMessage(e.target.value)} placeholder="Describe your issue in detail..." required /></div>
          <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end' }}>
            <button className="student-btn student-btn-ghost" onClick={() => setShowForm(false)}>Cancel</button>
            <button className="student-btn student-btn-primary" disabled={saving || !message} onClick={async () => { setSaving(true); try { await api.post('/student-support/', { message }); toast.success('Request submitted!'); setShowForm(false); setMessage(''); load() } catch { toast.error('Failed') } finally { setSaving(false) } }}>{saving ? 'Submitting...' : 'Submit Request'}</button>
          </div>
        </StudentModal>
      )}
    </div>
  )
}


// ── STUDENT TESTS (For QuizTest model - Manual Tests) ─────────────────────────────────────────
export function StudentTests() {
  const [tests, setTests] = useState([])
  const [loading, setLoading] = useState(true)
  const [activeTest, setActiveTest] = useState(null)
  const [testResults, setTestResults] = useState([])

  const loadTests = async () => {
    setLoading(true)
    try {
      const [testsRes, resultsRes] = await Promise.all([
        api.get('/student-tests/'),
        api.get('/test-results/')
      ])

      const allTests = testsRes.data.results || testsRes.data || []
      const completedTests = resultsRes.data.results || resultsRes.data || []

      // ── DEBUG: paste this output here ────────────────────────
      console.log('TEST OBJECT:', JSON.stringify(allTests[0]))
      console.log('RESULT OBJECT:', JSON.stringify(completedTests[0]))
      // ─────────────────────────────────────────────────────────

      const completedTestIds = new Set()
      completedTests.forEach(r => {
        if (r.test_id != null) completedTestIds.add(Number(r.test_id))
        if (r.test != null) completedTestIds.add(Number(r.test))
      })

      const availableTests = allTests.filter(test => test.has_submission != null
        ? !test.has_submission
        : !completedTestIds.has(Number(test.test_id || test.id)))

      setTests(availableTests)
      setTestResults(completedTests)

    } catch (err) {
      toast.error('Failed to load tests')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { loadTests() }, [])

  const startTest = async (test) => {
    if (test.two_day_window) {
      try {
        const clock = await api.post(`/assessments/test/${test.test_id}/start/`, {assignment_id:test.id})
        test = {...test, deadline:clock.data.deadline}
      } catch (err) { return toast.error(err.response?.data?.error || 'Unable to start test') }
    }
    // Only uploaded question papers skip the question API. Manually created
    // technical tests still have questions that students must be able to read.
    if (test.creation_method === 'upload') {
      setActiveTest({ ...test, questions: [], isUploadTest: true })
      return
    }
    try {
      const testId = test.test_id || test.id
      const response = await api.get(`/tests/${testId}/questions/`)
      setActiveTest({ ...test, questions: response.data.questions || [] })
    } catch (err) {
      console.error("Error loading questions:", err)
      toast.error("Failed to load test questions")
    }
  }

  if (activeTest) {
    return <TakeTestComponent test={activeTest} onDone={() => { setActiveTest(null); loadTests() }} />
  }

  if (loading) {
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentSpin />
      </div>
    )
  }

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader
        title="📋 My Tests"
        sub="Tests assigned by your trainer"
      />

      {/* Available Tests */}
      {tests.length > 0 && (
        <div className="student-card" style={{ marginBottom: 20 }}>
          <StudentSectionHeader title="Assigned Tests" count={tests.length} />
          <div style={{ padding: '0 22px 22px 22px' }}>
            <div className="student-row-grid-4">
              {tests.map(test => (
                <div key={test.id} className="student-card" style={{ padding: 0 }}>
                  <div style={{ padding: 18 }}>
                    <h5 style={{ margin: 0 }}>{test.test_title}</h5>
                    {test.test_description && (
                      <p style={{ color: T.slate, fontSize: 12, marginBottom: 12 }}>
                        {test.test_description}
                      </p>
                    )}
                    <div style={{ marginBottom: 16 }}>
                      <StudentBadge text={test.status || 'Upcoming'} variant={test.status === 'Active' ? 'success' : test.status === 'Expired' ? 'warning' : 'info'} />
                      <StudentBadge text={test.creation_method === 'upload' ? 'Question Paper' : `${test.total_questions || 0} Questions`} variant="info" style={{ marginLeft: 8 }} />
                    </div>
                    <div style={{ display: 'grid', gap: 6, fontSize: 12, color: T.slate, marginBottom: 14 }}>
                      <span><i className="fas fa-graduation-cap" style={{ marginRight: 6 }} />{test.course_name || 'Course'}</span>
                      <span><i className="fas fa-user-tie" style={{ marginRight: 6 }} />{test.trainer || 'Trainer'}</span>
                      <span><i className="far fa-calendar-alt" style={{ marginRight: 6 }} />{test.test_date || 'Date not set'} {test.start_time ? `- ${test.start_time}${test.end_time ? ` to ${test.end_time}` : ''}` : ''}</span>
                      <span><i className="far fa-clock" style={{ marginRight: 6 }} />{test.duration_minutes || 0} minutes</span>
                      {test.two_day_window && <small>This test is available for 48 hours from assignment or the selected date, whichever is later. Submit before your timer or the availability window ends.</small>}
                    </div>
                    <button
                      className="student-btn student-btn-primary"
                      style={{ width: 'auto', padding: '8px 13px' }}
                      onClick={() => startTest(test)}
                      disabled={test.status !== 'Active' || (test.test_type !== 'technical' && test.creation_method !== 'upload' && test.total_questions === 0)}
                    >
                      {test.test_type === 'technical' || test.creation_method === 'upload'
                        ? (test.status === 'Active' ? 'View & Submit Test' : test.status)
                        : test.total_questions === 0 ? 'No Questions' : test.status === 'Active' ? 'View Questions' : test.status}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Completed Tests History */}
      {/* Completed Tests History */}
      {testResults.length > 0 && (
        <div className="student-card" style={{ marginTop: 20 }}>
          <StudentSectionHeader title="📊 Completed Tests History" count={testResults.length} />
          <div style={{ overflowX: 'auto' }}>
            <table className="student-table">
              <thead>
                <tr>
                  <th>Test Name</th>
                  <th>Score</th>
                  <th>Percentage</th>
                  <th>Result</th>
                  <th>Submitted</th>
                </tr>
              </thead>
              <tbody>
                {testResults.map((result, idx) => (
                  <tr key={result.id || idx}>
                    <td style={{ fontWeight: 600 }}>{result.test_title || 'Test'}</td>
                    <td>
                      {result.manual_mark != null
                        ? `${result.manual_mark}/${result.max_marks || 100}`
                        : result.test_type === 'technical' || result.creation_method === 'upload'
                          ? 'Waiting for mark'
                          : `${result.score || 0}/${result.total_questions || 0}`}
                    </td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <div style={{ flex: 1, height: 6, background: '#e9ecef', borderRadius: 3, minWidth: 60 }}>
                          <div style={{
                            height: '100%',
                            width: `${result.percentage || 0}%`,
                            background: (result.percentage || 0) >= 50 ? T.sage : T.rose,
                            borderRadius: 3
                          }} />
                        </div>
                        <strong>{result.manual_mark == null && (result.test_type === 'technical' || result.creation_method === 'upload') ? 'Pending' : `${(result.percentage || 0).toFixed(1)}%`}</strong>
                      </div>
                    </td>
                    <td>
                      <StudentBadge
                        text={result.manual_mark == null && (result.test_type === 'technical' || result.creation_method === 'upload') ? '⏳ Submitted' : (result.percentage || 0) >= 50 ? '✅ Passed' : '❌ Failed'}
                        variant={result.manual_mark == null && (result.test_type === 'technical' || result.creation_method === 'upload') ? 'pending' : (result.percentage || 0) >= 50 ? 'success' : 'danger'}
                      />
                    </td>
                    <td style={{ fontSize: 12, color: T.slate }}>
                      {result.submitted_at
                        ? new Date(result.submitted_at).toLocaleDateString('en-IN')
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* No tests message */}
      {tests.length === 0 && testResults.length === 0 && (
        <div className="student-card">
          <StudentEmpty msg="No tests assigned yet" icon="fa-file-alt" />
        </div>
      )}

      {/* All completed message */}
      {tests.length === 0 && testResults.length > 0 && (
        <div className="student-card">
          <div className="student-empty">
            <div className="student-empty-icon">
              <i className="fas fa-trophy" style={{ color: T.amber, fontSize: 48 }} />
            </div>
            <p style={{ fontFamily: "'Playfair Display'", fontSize: 16, fontWeight: 600 }}>
              🎉 Congratulations! 🎉
            </p>
            <p style={{ color: T.slate, marginTop: 8 }}>
              You've completed all assigned tests!
            </p>
          </div>
        </div>
      )}
    </div>
  )
}


// ── TAKE TEST COMPONENT (For QuizTest model) ─────────────────────────────────────────
function TakeTestComponent({ test, onDone }) {
  const [answers, setAnswers] = useState({})
  const [current, setCurrent] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState(null)
  const [submissionFile, setSubmissionFile] = useState(null)
  const [submissionFiles, setSubmissionFiles] = useState([])
  const questions = test.questions || []
  const [clockNow, setClockNow] = useState(Date.now)
  const secondsLeft = Math.max(0, Math.ceil((Date.parse(test.deadline) - clockNow) / 1000))
  const clockLabel = test.deadline ? `Time left: ${Math.floor(secondsLeft / 60)}:${String(secondsLeft % 60).padStart(2, '0')}` : ''
  useEffect(() => {
    if (!test.deadline || result) return
    const tick = setInterval(() => setClockNow(Date.now()), 1000)
    const timer = setTimeout(() => { toast.error('Your test time has expired.'); onDone() }, Math.max(0, Date.parse(test.deadline) - Date.now()))
    return () => { clearTimeout(timer); clearInterval(tick) }
  }, [test.deadline, result, onDone])

  const submitUploadTest = async () => {
    if (!submissionFile && submissionFiles.length === 0) return toast.error('Please choose your answer file or folder.')
    setSubmitting(true)
    try {
      const fd = new FormData()
      fd.append('assignment_id', test.id)
      if (submissionFiles.length > 0) {
        submissionFiles.forEach(file => fd.append('submission_files', file))
      } else {
        fd.append('submission_file', submissionFile)
      }
      const response = await api.post(`/tests/${test.test_id || test.id}/take/`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
      toast.success(response.data?.message || 'Test submitted successfully!')
      setResult({
        ...response.data,
        total_marks: response.data?.total_marks ?? response.data?.total_questions ?? 0,
      })
      setTimeout(() => onDone(), 1400)
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to submit test')
      setSubmitting(false)
    }
  }

  if (test.isUploadTest || test.creation_method === 'upload') {
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentPageHeader
          title={test.test_title || test.title || 'Technical Test'}
          sub={clockLabel || `${test.course_name || 'Course'} - ${test.test_date || 'Date not set'}`}
          btn={<button className="student-btn student-btn-ghost" onClick={onDone}>Back to Tests</button>}
        />
        <div className="student-card" style={{ maxWidth: 720, margin: '0 auto' }}>
          <StudentSectionHeader title="Question Paper Submission" />
          <div style={{ padding: 22, display: 'grid', gap: 16 }}>
            {test.instructions && (
              <div className="student-alert-info">
                <strong>Instructions:</strong> {test.instructions}
              </div>
            )}
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              {test.question_paper_url && (
                <a className="student-btn student-btn-primary" href={test.question_paper_url} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}>
                  <i className="fas fa-file" /> View Test File
                </a>
              )}
            </div>
            <div className="student-fg">
              <label className="student-label">Upload Answer File *</label>
              <input
                className="student-input"
                type="file"
                accept="*/*"
                onChange={e => {
                  setSubmissionFile(e.target.files?.[0] || null)
                  setSubmissionFiles([])
                }}
              />
            </div>
            <div className="student-fg">
              <label className="student-label">Or Upload Answer Folder</label>
              <input
                className="student-input"
                type="file"
                multiple
                webkitdirectory="true"
                directory="true"
                onChange={e => {
                  setSubmissionFiles(Array.from(e.target.files || []))
                  setSubmissionFile(null)
                }}
              />
              <small style={{ color: T.slate }}>Folder files will be saved as one ZIP for your mentor to view.</small>
            </div>
            <button className="student-btn student-btn-success" style={{ width: 'auto', justifySelf: 'start' }} type="button" onClick={submitUploadTest} disabled={submitting || (!submissionFile && submissionFiles.length === 0)}>
              <i className="fas fa-paper-plane" /> {submitting ? 'Submitting...' : 'Submit Test'}
            </button>
          </div>
        </div>
      </div>
    )
  }

  if (test.test_type === 'technical') {
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentPageHeader
          title={test.test_title}
          sub={clockLabel || `${test.course_name || 'Course'} - ${test.test_date || 'Date not set'}`}
          btn={<button className="student-btn student-btn-ghost" onClick={onDone}>Back to Tests</button>}
        />
        <div className="student-card">
          <StudentSectionHeader title="Technical Questions" count={questions.length} />
          <div style={{ padding: 22, display: 'grid', gap: 14 }}>
            {test.instructions && (
              <div className="student-alert-info">
                <strong>Instructions:</strong> {test.instructions}
              </div>
            )}
            {questions.length === 0 ? (
              <StudentEmpty msg="No technical questions found" icon="fa-file-alt" />
            ) : questions.map((q, idx) => (
              <div key={q.id || idx} style={{ padding: 16, border: `1px solid ${T.border}`, borderRadius: 10, background: '#fff' }}>
                <div style={{ fontWeight: 800, color: T.navy, marginBottom: 8 }}>Question {idx + 1}</div>
                <p style={{ margin: 0, color: T.slate }}>{q.question_text}</p>
              </div>
            ))}
            <div className="student-fg" style={{ marginTop: 8 }}>
              <label className="student-label">Upload Answer File *</label>
              <input
                className="student-input"
                type="file"
                accept="*/*"
                onChange={e => {
                  setSubmissionFile(e.target.files?.[0] || null)
                  setSubmissionFiles([])
                }}
              />
            </div>
            <div className="student-fg">
              <label className="student-label">Or Upload Answer Folder</label>
              <input
                className="student-input"
                type="file"
                multiple
                webkitdirectory="true"
                directory="true"
                onChange={e => {
                  setSubmissionFiles(Array.from(e.target.files || []))
                  setSubmissionFile(null)
                }}
              />
              <small style={{ color: T.slate }}>Folder files will be saved as one ZIP for your mentor to view.</small>
            </div>
            <button className="student-btn student-btn-success" style={{ width: 'auto', justifySelf: 'start' }} type="button" onClick={submitUploadTest} disabled={submitting || (!submissionFile && submissionFiles.length === 0)}>
              <i className="fas fa-paper-plane" /> {submitting ? 'Submitting...' : 'Submit Test'}
            </button>
          </div>
        </div>
      </div>
    )
  }

  // In TakeTestComponent, update the submitTest function:

  const submitTest = async () => {
    const answeredCount = Object.keys(answers).length
    if (answeredCount < questions.length && !window.confirm(`You have answered ${answeredCount}/${questions.length} questions. Submit anyway?`)) {
      return
    }

    setSubmitting(true)
    try {
      const response = await api.post(`/tests/${test.test_id}/take/`, { answers, assignment_id:test.id })

      // Show success message
      toast.success('Test submitted successfully!')

      // Set result data from response
      if (response.data) {
        setResult(response.data)
      }

      // Wait 2 seconds then go back to test list (which will refresh and hide this test)
      setTimeout(() => {
        onDone()  // This calls loadTests() in parent
      }, 2000)

    } catch (err) {
      console.error("Submission error:", err)
      toast.error(err.response?.data?.error || 'Failed to submit test')
      setSubmitting(false)
    }
  }

  if (result) {
    if (test.isUploadTest || test.creation_method === 'upload' || test.test_type === 'technical') {
      return (
        <div className="student-root">
          <StudentStyles />
          <div className="student-card" style={{ maxWidth: 520, margin: '40px auto', textAlign: 'center' }}>
            <div style={{ padding: 40 }}>
              <div style={{ fontSize: 58, marginBottom: 18 }}>📤</div>
              <h3 style={{ color: T.sage }}>Test Submitted</h3>
              <p style={{ color: T.slate, lineHeight: 1.6 }}>
                {result.message || 'Your answer file has been submitted. Your mentor will update the mark after review.'}
              </p>
              <button className="student-btn student-btn-primary" onClick={onDone}>
                Back to Tests
              </button>
            </div>
          </div>
        </div>
      )
    }
    const passed = result.percentage >= 50
    return (
      <div className="student-root">
        <StudentStyles />
        <div className="student-card" style={{ maxWidth: 500, margin: '40px auto', textAlign: 'center' }}>
          <div style={{ padding: 40 }}>
            <div style={{ fontSize: 64, marginBottom: 20 }}>{passed ? '🎉' : '😔'}</div>
            <h3 style={{ color: passed ? T.sage : T.rose }}>
              {passed ? 'Congratulations!' : 'Better Luck Next Time'}
            </h3>
            <div style={{ fontSize: 48, fontWeight: 700, color: passed ? T.sage : T.rose, margin: '16px 0' }}>
              {result.percentage}%
            </div>
            <p>Your Score: <strong>{result.score}/{result.total_questions}</strong></p>
            <button className="student-btn student-btn-primary" onClick={onDone}>
              Back to Tests
            </button>
          </div>
        </div>
      </div>
    )
  }

  if (questions.length === 0) {
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentPageHeader title={test.test_title} />
        <div className="student-card" style={{ textAlign: 'center', padding: 60 }}>
          <i className="fas fa-exclamation-triangle fa-3x" style={{ color: T.amber, marginBottom: 16 }} />
          <h5>No questions available for this test</h5>
          <button className="student-btn student-btn-primary" onClick={onDone}>
            Back to Tests
          </button>
        </div>
      </div>
    )
  }

  const q = questions[current]
  const answeredCount = Object.keys(answers).length

  if (!q) {
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentPageHeader title={quiz.title || 'Quiz'} btn={<button className="student-btn student-btn-ghost" onClick={finishQuizView}>Back to Quizzes</button>} />
        <div className="student-card">
          <StudentEmpty msg="No questions found for this quiz" icon="fa-question-circle" />
        </div>
      </div>
    )
  }

  return (
    <div className="student-root">
      <StudentStyles />
      <div className="student-page-header" style={{ justifyContent: 'space-between' }}>
        <div>
          <h3>{test.test_title}</h3>
          <p>Question {current + 1} of {questions.length} {clockLabel}</p>
        </div>
        <button className="student-btn student-btn-ghost student-btn-sm" onClick={onDone}>
          Exit
        </button>
      </div>

      <div className="student-row-grid-2" style={{ alignItems: 'start' }}>
        {/* Question Card */}
        <div className="student-card">
          <div style={{ padding: 24 }}>
            <div className="student-alert-info" style={{ marginBottom: 20 }}>
              Progress: {answeredCount} / {questions.length} answered ({Math.round(answeredCount / questions.length * 100)}%)
            </div>

            <h5 style={{ marginBottom: 20 }}>
              {current + 1}. {q.question_text}
            </h5>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {[
                { key: 'option1', label: 'A', value: q.option1 },
                { key: 'option2', label: 'B', value: q.option2 },
                { key: 'option3', label: 'C', value: q.option3 },
                { key: 'option4', label: 'D', value: q.option4 }
              ].filter(opt => opt.value && opt.value.trim()).map((opt) => (
                <label
                  key={opt.key}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 12,
                    padding: '12px 16px',
                    borderRadius: 10,
                    border: `2px solid ${answers[q.id] === opt.key ? T.amber : T.border}`,
                    background: answers[q.id] === opt.key ? `${T.amber}10` : '#fff',
                    cursor: 'pointer'
                  }}
                >
                  <input
                    type="radio"
                    name={`q_${q.id}`}
                    value={opt.key}
                    checked={answers[q.id] === opt.key}
                    onChange={() => setAnswers({ ...answers, [q.id]: opt.key })}
                    style={{ accentColor: T.amber }}
                  />
                  <span style={{ fontWeight: 600 }}>{opt.label}.</span>
                  <span>{opt.value}</span>
                </label>
              ))}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 32 }}>
              <button
                className="student-btn student-btn-ghost"
                onClick={() => setCurrent(c => c - 1)}
                disabled={current === 0}
              >
                ← Previous
              </button>
              {current < questions.length - 1 ? (
                <button className="student-btn student-btn-primary" onClick={() => setCurrent(c => c + 1)}>
                  Next →
                </button>
              ) : (
                <button
                  className="student-btn student-btn-success"
                  onClick={submitTest}
                  disabled={submitting}
                >
                  {submitting ? 'Submitting...' : 'Submit Test'}
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Navigator Card */}
        <div className="student-card">
          <div className="student-card-header">
            <h5>Question Navigator</h5>
          </div>
          <div style={{ padding: 20 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {questions.map((_, idx) => {
                const isAnswered = answers[questions[idx].id]
                return (
                  <button
                    key={idx}
                    onClick={() => setCurrent(idx)}
                    style={{
                      width: 40,
                      height: 40,
                      borderRadius: 10,
                      background: isAnswered ? T.sage : (current === idx ? T.amber : '#e9ecef'),
                      color: isAnswered || current === idx ? '#fff' : T.slate,
                      border: 'none',
                      fontWeight: 600,
                      cursor: 'pointer'
                    }}
                  >
                    {idx + 1}
                  </button>
                )
              })}
            </div>
            <div className="student-divider" />
            <div>
              <p><span style={{ color: T.sage }}>●</span> Answered ({answeredCount})</p>
              <p><span style={{ color: '#e9ecef' }}>●</span> Unanswered ({questions.length - answeredCount})</p>
              <p><span style={{ color: T.amber }}>●</span> Current Question</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}



// Student quiz list
export function StudentQuizList() {
  const [quizzes, setQuizzes] = useState([])
  const [completedQuizzes, setCompletedQuizzes] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [activeQuiz, setActiveQuiz] = useState(null)
  const [review, setReview] = useState(null)
  const [reviewLoading, setReviewLoading] = useState(false)

  const loadReview = async (attemptId) => {
    if (!attemptId) {
      toast.error('Result details not available')
      return
    }

    setReviewLoading(true)
    try {
      const response = await api.get(`/quiz/result/${attemptId}/`)
      setReview(response.data)
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to load quiz review')
    } finally {
      setReviewLoading(false)
    }
  }

  const loadQuizzes = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await api.get('/quiz/student/')
      const payload = response.data?.results || response.data || []
      const allQuizzes = Array.isArray(payload) ? payload.filter(Boolean) : []
      const available = [], completed = []
      allQuizzes.forEach(quiz => {
        const userAttempts = Number(quiz.user_attempts || 0)
        const maxAttempts = Number(quiz.max_attempts || 0)
        if (maxAttempts > 0 && userAttempts >= maxAttempts) completed.push(quiz)
        else available.push(quiz)
      })
      setQuizzes(available)
      setCompletedQuizzes(completed)
    } catch (err) {
      const message = err.response?.data?.error || err.response?.data?.detail || err.message || 'Failed to load quizzes'
      setError(message)
      toast.error(message)
      setQuizzes([])
      setCompletedQuizzes([])
    }
    finally { setLoading(false) }
  }

  useEffect(() => { loadQuizzes() }, [])

  if (activeQuiz) return <TakeQuiz quiz={activeQuiz} onDone={() => { setActiveQuiz(null); loadQuizzes() }} />

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="📝 Quizzes" sub="Attempt your assigned quizzes" />
      {loading ? <StudentSpin /> : error ? (
        <div className="student-card">
          <StudentEmpty msg={error} icon="fa-triangle-exclamation" />
          <div style={{ textAlign: 'center', paddingBottom: 24 }}>
            <button className="student-btn student-btn-primary" onClick={loadQuizzes}>Retry</button>
          </div>
        </div>
      ) : quizzes.length === 0 && completedQuizzes.length === 0 ? (
        <div className="student-card"><StudentEmpty msg="No quizzes assigned yet" icon="fa-question-circle" /></div>
      ) : (
        <>
          {quizzes.length > 0 && (
            <>
              <h4 className="student-card-header" style={{ marginBottom: 16 }}>📌 Available Quizzes</h4>
              <div className="student-row-grid-4">
                {quizzes.map(q => (
                  <div key={q.id} className="student-card" style={{ padding: 0 }}>
                    <div style={{ padding: 18 }}>
                      <h5 style={{ margin: 0 }}>{q.title}</h5>
                      {q.description && <p style={{ color: T.slate, fontSize: 12, marginBottom: 12 }}>{q.description}</p>}
                      <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
                        <StudentBadge text={`${q.total_questions} Questions`} variant="info" />
                        <StudentBadge text={`${q.duration_minutes} min`} variant="warning" />
                        <StudentBadge text={`Pass: ${q.passing_marks}%`} variant="default" />
                      </div>
                      {q.user_attempts > 0 && q.best_score && <div className="student-alert-info" style={{ marginBottom: 12, padding: '6px 12px' }}><i className="fas fa-star" /> Best Score: {q.best_score}%</div>}
                      {(q.start_date || q.end_date) && <div style={{ fontSize: 12, marginBottom: 8 }}>{q.start_date ? new Date(q.start_date).toLocaleString('en-IN') : ''} {q.end_date ? `- ${new Date(q.end_date).toLocaleString('en-IN')}` : ''}</div>}
                      {Object.entries(q.batch_schedules || {}).map(([id, schedule]) => <div key={id} style={{ fontSize: 12, marginBottom: 8 }}>{schedule.test_date} · {schedule.duration_minutes ? `${schedule.duration_minutes} minutes. Available for 48 hours from assignment or the selected date, whichever is later. Submit before your timer or the availability window ends.` : `${schedule.start_time} - ${schedule.end_time}`}</div>)}
                      <button className="student-btn student-btn-primary" style={{ width: 'auto', padding: '8px 13px' }} disabled={q.status === 'upcoming' || q.status === 'expired'} onClick={() => setActiveQuiz(q)}>{q.status === 'upcoming' ? 'Upcoming' : q.status === 'expired' ? 'Expired' : q.user_attempts > 0 ? '🔄 Retake Quiz' : '▶️ Start Quiz'}</button>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
          {completedQuizzes.length > 0 && (
            <div className="student-card" style={{ marginTop: 20 }}>
              <StudentSectionHeader title="📊 Completed Quizzes History" count={completedQuizzes.length} />
              <div style={{ overflowX: 'auto' }}>
                <table className="student-table">
                  <thead><tr><th>Quiz Name</th><th>Questions</th><th>Best Score</th><th>Attempts</th><th>Max Attempts</th><th>Status</th><th>Review</th></tr></thead>
                  <tbody>
                    {completedQuizzes.map(quiz => (
                      <tr key={quiz.id}>
                        <td style={{ fontWeight: 600 }}>{quiz.title}</td>
                        <td>{quiz.total_questions}</td>
                        <td><StudentBadge text={`${quiz.best_score || 0}%`} variant={quiz.best_score >= quiz.passing_marks ? 'success' : 'danger'} /></td>
                        <td>{quiz.user_attempts}</td>
                        <td>{quiz.max_attempts || '∞'}</td>
                        <td><StudentBadge text="Completed" variant="success" /></td>
                        <td>
                          <button className="student-btn student-btn-sm student-btn-primary" onClick={() => loadReview(quiz.last_attempt_id)} disabled={reviewLoading}>
                            View
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          {review && <QuizReviewPanel review={review} onClose={() => setReview(null)} />}
        </>
      )}
    </div>
  )
}

function QuizReviewPanel({ review, onClose }) {
  const questions = review.questions || []

  return (
    <div className="student-card" style={{ marginTop: 20 }}>
      <div className="student-card-header">
        <div>
          <h5>{review.quiz_title || 'Quiz Review'}</h5>
          <div style={{ color: T.slate, fontSize: 12, marginTop: 4 }}>
            Score {review.score || 0}/{review.total_marks || 0} | {Number(review.percentage || 0).toFixed(1)}%
          </div>
        </div>
        <button className="student-btn student-btn-sm student-btn-ghost" onClick={onClose}>Close</button>
      </div>
      <div style={{ padding: 20, display: 'grid', gap: 14 }}>
        {questions.map((q, index) => (
          <div key={q.question_id || index} style={{ border: `1px solid ${q.is_correct ? 'rgba(76,175,129,.28)' : 'rgba(232,72,85,.28)'}`, borderRadius: 12, padding: 16, background: q.is_correct ? 'rgba(76,175,129,.06)' : 'rgba(232,72,85,.06)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
              <strong>Q{q.question_number || index + 1}. {q.question_text}</strong>
              <StudentBadge text={q.is_correct ? 'Correct' : 'Wrong'} variant={q.is_correct ? 'success' : 'danger'} />
            </div>
            <div style={{ display: 'grid', gap: 8, fontSize: 13 }}>
              <div><strong>Your answer:</strong> {q.selected_answer} - {q.selected_option_text}</div>
              <div><strong>Correct answer:</strong> {q.correct_answer} - {q.correct_option_text}</div>
              <div><strong>Marks:</strong> {q.marks_obtained || 0}/{q.marks || 0}</div>
              {q.explanation && <div><strong>Explanation:</strong> {q.explanation}</div>}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function TakeQuiz({ quiz, onDone }) {
  const [answers, setAnswers] = useState({})
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState(null)
  const [current, setCurrent] = useState(0)
  const [timeLeft, setTimeLeft] = useState(quiz.duration_minutes * 60)
  const deadlineRef = useRef(0)
  const [quizStarted, setQuizStarted] = useState(false)
  const [agreedToRules, setAgreedToRules] = useState(false)
  const confirmDialogOpenRef = useRef(false)
  const autoEndingRef = useRef(false)

  const questions = quiz.questions || []

  const enterQuizFullscreen = async () => {
    try {
      if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
        await document.documentElement.requestFullscreen()
      }
    } catch {
      // Browser may block fullscreen; the fixed quiz shell still covers the app UI.
    }
  }

  const exitQuizFullscreen = async () => {
    try {
      if (document.fullscreenElement && document.exitFullscreen) {
        await document.exitFullscreen()
      }
    } catch {
      // Ignore browser fullscreen cleanup failures.
    }
  }

  const handleStartQuiz = async () => {
    let seconds = quiz.duration_minutes * 60
    if (quiz.two_day_window) {
      try {
        const clock = await api.post(`/assessments/quiz/${quiz.id}/start/`)
        seconds = clock.data.seconds
      } catch (err) { return toast.error(err.response?.data?.error || 'Unable to start quiz') }
    }
    deadlineRef.current = Date.now() + seconds * 1000
    setTimeLeft(seconds)
    setQuizStarted(true)
    await enterQuizFullscreen()
  }

  const finishQuizView = async () => {
    await exitQuizFullscreen()
    onDone()
  }

  useEffect(() => {
    if (!quizStarted || result) return
    if (timeLeft <= 0) { submitQuiz({ skipConfirm: true, timedOut: true }); return }
    const timer = setInterval(() => setTimeLeft(Math.max(0, Math.ceil((deadlineRef.current - Date.now()) / 1000))), 250)
    return () => clearInterval(timer)
  }, [timeLeft, quizStarted, result])

  useEffect(() => {
    if (result) exitQuizFullscreen()
  }, [result])

  useEffect(() => () => { exitQuizFullscreen() }, [])

  const formatTime = (seconds) => {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}:${secs.toString().padStart(2, '0')}`
  }

  const submitQuiz = async ({ skipConfirm = false, autoEnd = false, timedOut = false } = {}) => {
    if (submitting) return
    const answeredCount = Object.keys(answers).length
    if (!skipConfirm && answeredCount < questions.length) {
      confirmDialogOpenRef.current = true
      const shouldSubmit = window.confirm(`You have answered ${answeredCount}/${questions.length} questions. Submit anyway?`)
      confirmDialogOpenRef.current = false
      if (!shouldSubmit) return
    }
    setSubmitting(true)
    try {
      const response = await api.post(`/quiz/${quiz.id}/take/`, { answers, auto_submitted: timedOut })
      try {
        const resultResponse = await api.get(`/quiz/result/${response.data.attempt_id}/`)
        setResult(resultResponse.data)
      } catch {
        setResult({
          quiz_title: quiz.title,
          score: response.data.score || 0,
          total_marks: response.data.total_marks || 0,
          percentage: response.data.percentage || 0,
          is_passed: response.data.is_passed,
          correct_count: response.data.correct_count || 0,
          wrong_count: Math.max((response.data.total_questions || questions.length) - (response.data.correct_count || 0), 0),
          questions: [],
        })
      }
      toast.success(timedOut ? 'Time is up. Your quiz has been submitted.' : autoEnd ? 'Quiz ended because you switched away from the quiz window.' : 'Quiz submitted successfully!')
    } catch (err) {
      toast.error(err.response?.data?.error || 'Submission failed')
    }
    finally {
      autoEndingRef.current = false
      setSubmitting(false)
    }
  }

  const handleExitQuiz = () => {
    confirmDialogOpenRef.current = true
    const shouldExit = window.confirm('Exit and end this quiz now? Your current answers will be submitted.')
    confirmDialogOpenRef.current = false
    if (!shouldExit) return
    submitQuiz({ skipConfirm: true })
  }

  useEffect(() => {
    if (!quizStarted || result) return

    const askToEndForSwitch = () => {
      if (submitting || result || confirmDialogOpenRef.current || autoEndingRef.current) return
      autoEndingRef.current = true
      confirmDialogOpenRef.current = true
      const shouldEnd = window.confirm('You are switching the tab. Do you want to end this quiz?')
      confirmDialogOpenRef.current = false
      if (shouldEnd) {
        submitQuiz({ skipConfirm: true, autoEnd: true })
        return
      }
      autoEndingRef.current = false
      setTimeout(() => {
        window.focus()
        enterQuizFullscreen()
      }, 100)
    }

    const handleVisibilityChange = () => {
      if (document.hidden) askToEndForSwitch()
    }

    const handleKeyDown = (event) => {
      const key = event.key.toLowerCase()
      const switchingShortcut =
        (event.ctrlKey && ['tab', 'l', 'r', 'w', 't', 'n'].includes(key)) ||
        (event.altKey && ['tab', 'arrowleft', 'arrowright', 'f4'].includes(key)) ||
        key === 'f5'

      if (!switchingShortcut) return
      event.preventDefault()
      event.stopPropagation()
      askToEndForSwitch()
    }

    window.addEventListener('blur', askToEndForSwitch)
    window.addEventListener('keydown', handleKeyDown, true)
    document.addEventListener('visibilitychange', handleVisibilityChange)
    return () => {
      window.removeEventListener('blur', askToEndForSwitch)
      window.removeEventListener('keydown', handleKeyDown, true)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
  }, [quizStarted, result, submitting, answers])

  if (!quizStarted && !result) {
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentPageHeader title={quiz.title} btn={<button className="student-btn student-btn-ghost" onClick={finishQuizView}>Exit</button>} />
        <div className="student-card" style={{ maxWidth: 600, margin: '0 auto', textAlign: 'center' }}>
          <div style={{ padding: 32 }}>
            <div style={{ fontSize: 48, marginBottom: 20 }}>📝</div>
            <h3>Ready to start?</h3>
            <div style={{ margin: '20px 0' }}><p><strong>Duration:</strong> {quiz.duration_minutes} minutes</p><p><strong>Questions:</strong> {questions.length}</p><p><strong>Passing marks:</strong> {quiz.passing_marks}%</p></div>
            <div className="student-alert-info" style={{ margin: '20px 0', textAlign: 'left' }}>
              <strong>Quiz Instructions</strong>
              <p style={{ margin: '8px 0 0' }}>Do not switch tabs, use Alt+Tab, minimize the browser, or leave the quiz window after starting. If you try to switch, you must choose whether to end this quiz or continue.</p>
            </div>
            <label style={{ display: 'flex', gap: 10, alignItems: 'flex-start', justifyContent: 'center', marginBottom: 18, cursor: 'pointer', fontWeight: 700 }}>
              <input type="checkbox" checked={agreedToRules} onChange={e => setAgreedToRules(e.target.checked)} style={{ marginTop: 3, accentColor: T.amber }} />
              <span>I agree to follow the quiz instructions.</span>
            </label>
            <button className="student-btn student-btn-primary" onClick={handleStartQuiz} disabled={!agreedToRules}>Agree and Continue</button>
          </div>
        </div>
      </div>
    )
  }

  if (result) {
    const passed = result.percentage >= quiz.passing_marks
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentPageHeader title={`Quiz Result: ${quiz.title}`} btn={<button className="student-btn student-btn-ghost" onClick={finishQuizView}>Back to Quizzes</button>} />
        <div className="student-card" style={{ maxWidth: 500, margin: '0 auto 20px', textAlign: 'center' }}>
          <div style={{ padding: 32 }}>
            <div style={{ fontSize: 64, marginBottom: 20 }}>{passed ? '🎉' : '😔'}</div>
            <h3 style={{ color: passed ? T.sage : T.rose }}>{passed ? 'Congratulations!' : 'Better Luck Next Time'}</h3>
            <div style={{ fontSize: 48, fontWeight: 700, color: passed ? T.sage : T.rose, margin: '16px 0' }}>{result.percentage}%</div>
            <p>Your Score: <strong>{result.score}/{result.total_marks}</strong></p>
            <p>Correct: {result.correct_count} | Wrong: {result.wrong_count}</p>
            <button className="student-btn student-btn-primary" onClick={finishQuizView}>Back to Quizzes</button>
          </div>
        </div>
        <QuizReviewPanel review={result} onClose={finishQuizView} />
      </div>
    )
  }

  const q = questions[current]
  const answeredCount = Object.keys(answers).length

  return (
    <div className="student-root" style={{ position: 'fixed', inset: 0, zIndex: 9999, width: '100vw', height: '100vh', overflow: 'auto', background: '#f8fafc', padding: '24px clamp(16px, 3vw, 44px) 92px' }}>
      <StudentStyles />
      <div className="student-page-header" style={{ justifyContent: 'space-between' }}>
        <div><h3>{quiz.title}</h3><p>Question {current + 1} of {questions.length}</p></div>
        <div><div className="student-badge" style={{ background: T.rose, color: '#fff', fontSize: 14 }}><i className="fas fa-hourglass-half" /> Time Left: {formatTime(timeLeft)}</div></div>
      </div>
      <div className="student-row-grid-2" style={{ alignItems: 'start' }}>
        <div className="student-card">
          <div style={{ padding: 24 }}>
            <div className="student-alert-info" style={{ marginBottom: 20 }}>Progress: {answeredCount} / {questions.length} answered ({Math.round(answeredCount / questions.length * 100)}%)</div>
            <h5 style={{ marginBottom: 20 }}>{current + 1}. {q.question_text}</h5>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {[['A', q.option_a], ['B', q.option_b], ['C', q.option_c], ['D', q.option_d]].filter(([, val]) => val && val.trim()).map(([key, opt]) => (
                <label key={key} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 16px', borderRadius: 10, border: `2px solid ${answers[q.id] === key ? T.amber : T.border}`, background: answers[q.id] === key ? `${T.amber}10` : '#fff', cursor: 'pointer' }}>
                  <input type="radio" name={`q-${q.id}`} value={key} checked={answers[q.id] === key} disabled={submitting || timeLeft <= 0} onChange={() => { if (Date.now() < deadlineRef.current) setAnswers(prev => ({ ...prev, [q.id]: key })) }} style={{ accentColor: T.amber }} />
                  <span style={{ fontWeight: 600 }}>{key}.</span> <span>{opt}</span>
                </label>
              ))}
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 32 }}>
              <button className="student-btn student-btn-ghost" onClick={() => setCurrent(c => c - 1)} disabled={current === 0}>← Previous</button>
              {current < questions.length - 1 ? <button className="student-btn student-btn-primary" onClick={() => setCurrent(c => c + 1)}>Next →</button> : <button className="student-btn student-btn-success" onClick={submitQuiz} disabled={submitting}>{submitting ? 'Submitting...' : 'Submit Quiz'}</button>}
            </div>
          </div>
        </div>
        <div className="student-card">
          <div className="student-card-header"><h5>Question Navigator</h5></div>
          <div style={{ padding: 20 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {questions.map((_, idx) => {
                const isAnswered = answers[questions[idx].id]
                return <button key={idx} onClick={() => setCurrent(idx)} style={{ width: 40, height: 40, borderRadius: 10, background: isAnswered ? T.sage : (current === idx ? T.amber : '#e9ecef'), color: isAnswered || current === idx ? '#fff' : T.slate, border: 'none', fontWeight: 600, cursor: 'pointer' }}>{idx + 1}</button>
              })}
            </div>
            <div className="student-divider" />
            <div className="student-hint"><p><span style={{ color: T.sage }}>●</span> Answered ({answeredCount})</p><p><span style={{ color: '#e9ecef' }}>●</span> Unanswered ({questions.length - answeredCount})</p><p><span style={{ color: T.amber }}>●</span> Current Question</p></div>
          </div>
        </div>
      </div>
      <button
        className="student-btn student-btn-danger"
        onClick={handleExitQuiz}
        disabled={submitting}
        style={{ position: 'fixed', right: 24, bottom: 22, zIndex: 10000, boxShadow: '0 14px 34px rgba(232,72,85,.32)' }}
      >
        {submitting ? 'Ending...' : 'Exit Quiz'}
      </button>
    </div>
  )
}

function PaymentRequestButton({ feeId, balance, fmt }) {
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState({ amount: '', payment_mode: 'cash', notes: '' })
  const [screenshot, setScreenshot] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  const submit = async () => {
    if (!form.amount || parseFloat(form.amount) <= 0) return toast.error('Enter valid amount')
    if (parseFloat(form.amount) > parseFloat(balance)) return toast.error(`Amount cannot exceed balance of ${fmt(balance)}`)
    setSubmitting(true)
    try {
      const fd = new FormData()
      fd.append('fee_id', feeId)
      fd.append('amount', form.amount)
      fd.append('payment_mode', form.payment_mode)
      fd.append('notes', form.notes)
      if (screenshot) fd.append('screenshot', screenshot)

      await api.post('/student/fee/payment-request/', fd, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
      toast.success('Payment request sent! Admin will verify and record it.')
      setShowForm(false)
      setForm({ amount: '', payment_mode: 'cash', notes: '' })
      setScreenshot(null)
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to send request')
    } finally { setSubmitting(false) }
  }

  return (
    <>
      <button
        className="student-btn student-btn-primary"
        onClick={() => setShowForm(true)}
        style={{ width: '100%' }}
      >
        <i className="fas fa-paper-plane" /> I Have Paid — Notify Admin
      </button>

      {showForm && (
        <StudentModal open onClose={() => setShowForm(false)} title="💸 Payment Notification" size="md">
          <div className="student-alert-info" style={{ marginBottom: 16 }}>
            <i className="fas fa-info-circle" style={{ marginRight: 8 }} />
            This will notify the admin that you have made a payment. Admin will verify and record it.
          </div>

          <div className="student-fg">
            <label className="student-label">Amount Paid (₹) *</label>
            <input
              className="student-input"
              type="number"
              placeholder={`Max: ${fmt(balance)}`}
              value={form.amount}
              onChange={e => setForm(p => ({ ...p, amount: e.target.value }))}
              max={balance}
              min={1}
            />
          </div>

          <div className="student-fg">
            <label className="student-label">Payment Mode *</label>
            <select className="student-select" value={form.payment_mode} onChange={e => setForm(p => ({ ...p, payment_mode: e.target.value }))}>
              <option value="cash">💵 Cash</option>
              <option value="upi">📱 UPI</option>
              <option value="bank_transfer">🏦 Bank Transfer</option>
              <option value="cheque">📝 Cheque</option>
            </select>
          </div>

          <div className="student-fg">
            <label className="student-label">Transaction ID / Notes (optional)</label>
            <input
              className="student-input"
              placeholder="e.g. UPI transaction ID, reference number..."
              value={form.notes}
              onChange={e => setForm(p => ({ ...p, notes: e.target.value }))}
            />
          </div>

          {/* ── Screenshot field ────────────────────────────────── */}
          <div className="student-fg">
            <label className="student-label">Payment Screenshot (optional)</label>
            {screenshot ? (
              <div style={{ background: '#e8f8f0', borderRadius: 10, padding: '10px 14px', display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                <i className="fas fa-image" style={{ color: T.sage, fontSize: 16 }} />
                <span style={{ flex: 1, fontSize: 13, fontWeight: 600, color: '#1a6b3e' }}>{screenshot.name}</span>
                <button
                  type="button"
                  className="student-btn student-btn-sm student-btn-ghost"
                  onClick={() => setScreenshot(null)}
                >
                  <i className="fas fa-times" />
                </button>
              </div>
            ) : (
              <input
                className="student-input"
                type="file"
                accept="image/*"
                onChange={e => setScreenshot(e.target.files[0] || null)}
              />
            )}
            <small style={{ color: T.slate, fontSize: 11 }}>Upload screenshot of your payment (JPG, PNG)</small>
          </div>
          {/* ─────────────────────────────────────────────────────── */}

          <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end', marginTop: 8 }}>
            <button className="student-btn student-btn-ghost" onClick={() => { setShowForm(false); setScreenshot(null) }}>Cancel</button>
            <button className="student-btn student-btn-primary" onClick={submit} disabled={submitting}>
              <i className={`fas ${submitting ? 'fa-spinner fa-spin' : 'fa-paper-plane'}`} />
              {submitting ? 'Sending...' : 'Send Notification'}
            </button>
          </div>
        </StudentModal>
      )}
    </>
  )
}

// ══════════════════════════════════════════════════════════════════════════════
// STUDENT FEE DETAILS
// ══════════════════════════════════════════════════════════════════════════════
export function StudentFeeDetails() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get('/student/fee/').then(r => setData(r.data)).finally(() => setLoading(false))
  }, [])

  const fmt = (n) => `₹${Number(n || 0).toLocaleString('en-IN')}`

const viewBillPdf = async (feeId) => {
  const toastId = toast.loading('Opening bill PDF...')

  try {
    const response = await api.get(`/fees/${feeId}/bill-link/`)
    window.open(response.data.url, '_blank', 'noopener,noreferrer')
    toast.success('Bill PDF opened!', { id: toastId })
  } catch (err) {
    console.error('Bill open error:', err)
    toast.error(err.response?.data?.error || 'Bill PDF is available only after admin approval', { id: toastId })
  }
}
  if (loading) return <div className="student-root"><StudentStyles /><StudentSpin /></div>

  const fee = data?.fee
  const transactions = data?.transactions || []

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="💰 Fee Details" sub="Your course fee and payment history" />

      {!fee ? (
        <div className="student-card">
          <StudentEmpty msg="No fee record found. Please contact your counselor." icon="fa-rupee-sign" />
        </div>
      ) : (
        <>
          {/* Stats */}
          <div className="student-stat-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)' }}>
            <div className="student-stat-card" style={{ background: '#fef5e4', border: 'none' }}>
              <div className="student-stat-icon" style={{ background: 'rgba(244,169,64,0.1)', color: T.amber }}>
                <i className="fas fa-rupee-sign" />
              </div>
              <div>
                <div className="student-stat-value" style={{ fontSize: 20 }}>{fmt(fee.total_fee)}</div>
                <div className="student-stat-label">Total Fee</div>
              </div>
            </div>
            <div className="student-stat-card" style={{ background: '#e8f8f0', border: 'none' }}>
              <div className="student-stat-icon" style={{ background: 'rgba(76,175,129,0.1)', color: T.sage }}>
                <i className="fas fa-check-circle" />
              </div>
              <div>
                <div className="student-stat-value" style={{ fontSize: 20 }}>{fmt(fee.amount_paid)}</div>
                <div className="student-stat-label">Amount Paid</div>
              </div>
            </div>
            <div className="student-stat-card" style={{ background: fee.balance > 0 ? '#fdeaec' : '#e8f8f0', border: 'none' }}>
              <div className="student-stat-icon" style={{ background: fee.balance > 0 ? 'rgba(232,72,85,0.1)' : 'rgba(76,175,129,0.1)', color: fee.balance > 0 ? T.rose : T.sage }}>
                <i className={`fas ${fee.balance > 0 ? 'fa-clock' : 'fa-check-double'}`} />
              </div>
              <div>
                <div className="student-stat-value" style={{ fontSize: 20, color: fee.balance > 0 ? T.rose : T.sage }}>{fmt(fee.balance)}</div>
                <div className="student-stat-label">Balance Due</div>
              </div>
            </div>
          </div>

          {/* Fee Summary Card */}
          <div className="student-card" style={{ marginBottom: 20 }}>
            <div className="student-card-header">
              <h5>📋 Fee Summary</h5>
              <StudentBadge
                text={fee.is_fully_paid ? '✅ Fully Paid' : '⏳ Payment Pending'}
                variant={fee.is_fully_paid ? 'success' : 'danger'}
              />
            </div>
            <div style={{ padding: '20px 22px' }}>
              {/* Progress Bar */}
              <div style={{ marginBottom: 20 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8, fontSize: 13, fontWeight: 600 }}>
                  <span>Payment Progress</span>
                  <span style={{ color: T.sage }}>
                    {fee.total_fee > 0 ? Math.round((fee.amount_paid / fee.total_fee) * 100) : 0}%
                  </span>
                </div>
                <div style={{ height: 10, background: '#e9ecef', borderRadius: 6, overflow: 'hidden' }}>
                  <div style={{
                    height: '100%',
                    width: `${fee.total_fee > 0 ? (fee.amount_paid / fee.total_fee) * 100 : 0}%`,
                    background: `linear-gradient(90deg, ${T.sage}, ${T.teal})`,
                    borderRadius: 6,
                    transition: 'width 0.5s ease'
                  }} />
                </div>
              </div>

              {/* Details Grid */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
                {[
                  ['Course', fee.course_name],
                  ['Batch', fee.batch_code || fee.display_name || fee.batch_number],
                  ['Total Fee', fmt(fee.total_fee)],
                  ['Amount Paid', fmt(fee.amount_paid)],
                  ['Balance Due', fmt(fee.balance)],
                  ['Status', fee.is_fully_paid ? 'Fully Paid' : 'Pending'],
                ].map(([label, value]) => (
                  <div key={label} style={{ background: T.white, borderRadius: 10, padding: '12px 16px', border: `1px solid ${T.border}` }}>
                    <div style={{ fontSize: 11, color: T.slate, fontWeight: 500, marginBottom: 4, textTransform: 'uppercase', letterSpacing: '0.5px' }}>{label}</div>
                    <div style={{ fontSize: 14, fontWeight: 700, color: T.navy }}>{value}</div>
                  </div>
                ))}
              </div>

              {/* Pending message — no pay button, just info */}
              {!fee.is_fully_paid && (
                <div className="student-alert-warning" style={{ marginTop: 16 }}>
                  <i className="fas fa-info-circle" style={{ marginRight: 8 }} />
                  You have a pending balance of <strong>{fmt(fee.balance)}</strong>. Please contact your counselor to make the payment.
                </div>
              )}
              {fee.bill_available && (
                <div className="student-alert-info" style={{ marginTop: 16 }}>
                  <i className="fas fa-file-pdf" style={{ marginRight: 8 }} />
                  Your approved bill PDF is ready. A secure bill link is also sent to your registered email.
                </div>
              )}
            </div>
          </div>

          {/* Payment History */}
          {transactions.length > 0 && (
            <div className="student-card">
              <div className="student-card-header">
                <h5>📜 Payment History</h5>
                <StudentBadge text={`${transactions.length} Transactions`} variant="info" />
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table className="student-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Amount</th>
                      <th>Payment Mode</th>
                      <th>Notes</th>
                      <th>Date</th>
                      <th>Bill</th>
                    </tr>
                  </thead>
                  <tbody>
                    {transactions.map((t, i) => (
                      <tr key={t.id}>
                        <td style={{ color: T.slate, fontSize: 12 }}>{i + 1}</td>
                        <td style={{ fontWeight: 700, color: T.sage }}>{fmt(t.amount)}</td>
                        <td>
                          <StudentBadge
                            text={t.payment_mode?.replace('_', ' ').toUpperCase()}
                            variant="info"
                          />
                        </td>
                        <td style={{ fontSize: 12, color: T.slate }}>{t.notes || '—'}</td>
                        <td style={{ fontSize: 12 }}>
                          {t.paid_at ? new Date(t.paid_at).toLocaleDateString('en-IN') : '—'}
                        </td>
                        <td>
                          <button
                            className="student-btn student-btn-sm student-btn-success"
                            onClick={() => viewBillPdf(fee.id)}
                          >
                            <i className="fas fa-file-pdf" /> View PDF
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Download full receipt if fully paid */}
              {fee.is_fully_paid && (
                <div style={{ padding: '16px 22px', borderTop: `1px solid ${T.border}` }}>
                  <button
                    className="student-btn student-btn-success"
                    onClick={() => viewBillPdf(fee.id)}
                    style={{ width: '100%' }}
                  >
                    <i className="fas fa-file-pdf" /> View Fee Bill PDF
                  </button>
                </div>
              )}
            </div>
          )}

          {/* No transactions yet */}
          {transactions.length === 0 && (
            <div className="student-card">
              <StudentEmpty msg="No payments recorded yet. Contact your counselor." icon="fa-receipt" />
            </div>
          )}
        </>
      )}
    </div>
  )
}

// ══════════════════════════════════════════════════════════════════════════════
// STUDENT COMPLETION REPORT
// ══════════════════════════════════════════════════════════════════════════════
export function StudentCertificates() {
  const [certificates, setCertificates] = useState([])
  const [loading, setLoading] = useState(true)
  const [openingId, setOpeningId] = useState(null)
  const [certificatePreview, setCertificatePreview] = useState(null)
  const [previewMaximized, setPreviewMaximized] = useState(false)

  useEffect(() => {
    let active = true
    api.get('/student/certificates/')
      .then(({ data }) => active && setCertificates(data?.results || []))
      .catch(error => {
        console.error('Certificate list load failed:', error)
        active && toast.error(error.response?.data?.error || 'Unable to load certificates')
      })
      .finally(() => active && setLoading(false))
    return () => { active = false }
  }, [])

  const openCertificate = async certificate => {
    setOpeningId(certificate.id)
    try {
      const response = await api.get(`/completed-students/${certificate.id}/certificate/`, { responseType: 'blob' })
      const pdfDocument = await pdfjsLib.getDocument({ data: await response.data.arrayBuffer() }).promise
      const page = await pdfDocument.getPage(1)
      const viewport = page.getViewport({ scale: 2 })
      const canvas = window.document.createElement('canvas')
      const context = canvas.getContext('2d', { alpha: false })
      canvas.width = viewport.width
      canvas.height = viewport.height
      await page.render({ canvasContext: context, viewport }).promise
      setCertificatePreview({ certificate, image: canvas.toDataURL('image/png') })
      setPreviewMaximized(false)
    } catch (error) {
      toast.error(error.response?.data?.error || 'Unable to open certificate')
    } finally {
      setOpeningId(null)
    }
  }

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader title="Certificates" sub="Your administrator-published course certificates." />
      {loading ? <StudentSpin /> : certificates.length === 0 ? (
        <div className="student-card"><StudentEmpty msg="No certificate is available yet. Your certificate will appear here after administrator approval." icon="fa-certificate" /></div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
          {certificates.map(certificate => (
            <div className="student-card" key={certificate.id} style={{ padding: 20 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 15 }}><div className="student-stat-icon" style={{ width: 42, height: 42, background: '#fef5e4', color: T.amber }}><i className="fas fa-certificate" /></div><div style={{ minWidth: 0 }}><strong style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={certificate.course_name}>{certificate.course_name}</strong><span style={{ color: T.slate, fontSize: 12 }}>{certificate.batch_id || 'Batch'}</span></div></div>
              <div style={{ display: 'grid', gap: 6, color: T.slate, fontSize: 12, marginBottom: 16 }}><span><strong>Student ID:</strong> {certificate.student_id}</span><span><strong>Published:</strong> {certificate.generated_at ? new Date(certificate.generated_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '-'}</span></div>
              <button type="button" className="student-btn student-btn-primary" style={{ width: 'auto', padding: '9px 14px' }} onClick={() => openCertificate(certificate)} disabled={openingId === certificate.id}><i className={`fas ${openingId === certificate.id ? 'fa-spinner fa-spin' : 'fa-eye'}`} /> {openingId === certificate.id ? 'Opening...' : 'View Certificate'}</button>
            </div>
          ))}
        </div>
      )}
      {certificatePreview && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Certificate preview"
          onClick={event => event.target === event.currentTarget && setCertificatePreview(null)}
          style={{ position: 'fixed', inset: 0, zIndex: 1400, background: 'rgba(8, 17, 30, 0.82)', padding: previewMaximized ? 12 : 28, display: 'grid', placeItems: 'center' }}
        >
          <section style={{ width: previewMaximized ? '100%' : 'min(100%, 980px)', height: previewMaximized ? '100%' : 'min(92vh, 820px)', borderRadius: previewMaximized ? 0 : 12, background: '#102035', boxShadow: '0 24px 80px rgba(0,0,0,.45)', overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
            <header style={{ minHeight: 54, padding: '0 16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, color: 'white', borderBottom: '1px solid rgba(255,255,255,.12)' }}>
              <div style={{ minWidth: 0 }}><strong style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{certificatePreview.certificate.course_name}</strong><span style={{ fontSize: 12, color: '#b8ccdf' }}>Course Completion Certificate</span></div>
              <div style={{ display: 'flex', gap: 8 }}>
                <button type="button" className="student-btn student-btn-sm student-btn-ghost" onClick={() => setPreviewMaximized(value => !value)} title={previewMaximized ? 'Exit full screen' : 'Maximize certificate'} style={{ color: 'white', borderColor: 'rgba(255,255,255,.35)' }}><i className={`fas ${previewMaximized ? 'fa-compress' : 'fa-expand'}`} /></button>
                <button type="button" className="student-btn student-btn-sm student-btn-ghost" onClick={() => setCertificatePreview(null)} style={{ color: 'white', borderColor: 'rgba(255,255,255,.35)' }}><i className="fas fa-times" /> Close</button>
              </div>
            </header>
            <div style={{ flex: 1, overflow: 'auto', padding: previewMaximized ? 20 : 16, display: 'grid', placeItems: 'start center', background: '#203044' }}>
              <img src={certificatePreview.image} alt={`${certificatePreview.certificate.course_name} certificate`} style={{ width: 'auto', maxWidth: '100%', minHeight: previewMaximized ? 'calc(100vh - 140px)' : undefined, objectFit: 'contain', background: 'white', boxShadow: '0 8px 24px rgba(0,0,0,.35)' }} />
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

export function StudentCompletionReport() {
  const [reports, setReports] = useState([])
  const [selectedId, setSelectedId] = useState('')
  const [loading, setLoading] = useState(true)
  const [downloading, setDownloading] = useState(false)

  useEffect(() => {
    let active = true
    api.get('/student/completion-report/')
      .then(({ data }) => {
        if (!active) return
        const rows = data?.results || []
        setReports(rows)
        setSelectedId(rows[0] ? String(rows[0].id) : '')
      })
      .catch(err => {
        console.error('Completion report load failed:', err)
        toast.error(err.response?.data?.error || 'Unable to load your completion report')
      })
      .finally(() => active && setLoading(false))
    return () => { active = false }
  }, [])

  const report = reports.find(item => String(item.id) === String(selectedId)) || reports[0]
  const fmtMoney = value => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
  const download = async () => {
    if (!report) return
    if (!report.is_completed) {
      toast.error('PDF download becomes available after this course is completed.')
      return
    }
    setDownloading(true)
    const toastId = toast.loading('Preparing your completion report...')
    try {
      const response = await api.get(`/student/completion-report/download/?report_id=${report.id}`, { responseType: 'blob' })
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }))
      const link = document.createElement('a')
      link.href = url
      link.download = `${(report.student?.name || 'student').replace(/\s+/g, '_')}_Completion_Report.pdf`
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
      toast.success('Completion report downloaded', { id: toastId })
    } catch (err) {
      console.error('Completion report download failed:', err)
      toast.error(err.response?.data?.error || 'Unable to download the report', { id: toastId })
    } finally {
      setDownloading(false)
    }
  }

  if (loading) return <div className="student-root"><StudentStyles /><StudentSpin /></div>
  if (!report) {
    return (
      <div className="student-root">
        <StudentStyles />
        <StudentPageHeader title="Course Reports" sub="Your course progress and completion records will appear here." />
        <div className="student-card"><StudentEmpty msg="No course report is available yet." icon="fa-file-alt" /></div>
      </div>
    )
  }

  const info = report.student || {}
  const batch = report.course_batch || {}
  const sessions = report.sessions || []
  const materials = report.materials || []
  const quizzes = report.quizzes || []
  const tests = report.tests || []
  const trainerContent = report.trainer_content_summary || []
  const attendance = report.attendance || {}
  const fees = report.fees || {}
  const mentorCounts = (field) => trainerContent
    .filter(item => Number(item[field] || 0) > 0)
    .map(item => `${item.trainer_name}: ${item[field]}`)

  const infoGrid = (items) => (
    <div className="student-row-grid-2" style={{ padding: '20px 22px' }}>
      {items.map(([label, value]) => (
        <div key={label} style={{ padding: '11px 13px', border: `1px solid ${T.border}`, borderRadius: 9, background: T.white }}>
          <div style={{ color: T.slate, fontSize: 10.5, textTransform: 'uppercase', fontWeight: 700, letterSpacing: '.4px', marginBottom: 4 }}>{label}</div>
          <div style={{ fontWeight: 600, fontSize: 13.5 }}>{value || '—'}</div>
        </div>
      ))}
    </div>
  )

  return (
    <div className="student-root">
      <StudentStyles />
      <StudentPageHeader
        title="Course Report"
        sub={report.is_completed ? 'Your completed course record, assessments and fee details.' : 'Your live course progress, assessments and fee details.'}
        btn={report.is_completed
          ? <button type="button" className="student-btn student-btn-primary" onClick={download} disabled={downloading}><i className="fas fa-file-pdf" />{downloading ? 'Preparing PDF...' : 'Download PDF'}</button>
          : <StudentBadge text="In Progress - PDF after completion" variant="info" />}
      />

      <div className="student-card" style={{ padding: '14px 22px', display: 'flex', alignItems: 'center', gap: 12 }}>
        <img src={iieLogo} alt="IIE - Empowering Dreams" style={{ width: 92, height: 48, objectFit: 'contain' }} />
        <div><strong style={{ fontSize: 15 }}>Course Completion Report</strong><div style={{ color: T.slate, fontSize: 12 }}>IIE Student Course Report</div></div>
      </div>

      {reports.length > 1 && (
        <div className="student-card" style={{ padding: 16 }}>
          <label className="student-label" htmlFor="completion-report-select">Course report</label>
          <select id="completion-report-select" className="student-select" value={selectedId} onChange={e => setSelectedId(e.target.value)}>
            {reports.map(item => <option key={item.id} value={item.id}>{item.course_batch?.course_name || 'Course'} - {item.course_batch?.batch_id || 'Batch'}{item.is_completed ? ' (Completed)' : ' (In Progress)'}</option>)}
          </select>
        </div>
      )}

      <div className="student-stat-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
        <div className="student-stat-card"><div className="student-stat-icon" style={{ background: '#e8f8f0', color: T.sage }}><i className="fas fa-check-double" /></div><div><div className="student-stat-value" style={{ fontSize: 21 }}>{batch.total_sessions_completed || 0}/{batch.total_sessions || 0}</div><div className="student-stat-label">Sessions Completed</div></div></div>
        <div className="student-stat-card"><div className="student-stat-icon" style={{ background: '#fef5e4', color: T.amber }}><i className="fas fa-book" /></div><div><div className="student-stat-value" style={{ fontSize: 21 }}>{materials.length}</div><div className="student-stat-label">Learning Materials</div></div></div>
        <div className="student-stat-card"><div className="student-stat-icon" style={{ background: '#e4f2fd', color: T.teal }}><i className="fas fa-clipboard-check" /></div><div><div className="student-stat-value" style={{ fontSize: 21 }}>{quizzes.length + tests.length}</div><div className="student-stat-label">Assessments Attended</div></div></div>
        <div className="student-stat-card"><div className="student-stat-icon" style={{ background: fees.pending_balance > 0 ? '#fdeaec' : '#e8f8f0', color: fees.pending_balance > 0 ? T.rose : T.sage }}><i className="fas fa-rupee-sign" /></div><div><div className="student-stat-value" style={{ fontSize: 21 }}>{fmtMoney(fees.pending_balance)}</div><div className="student-stat-label">Pending Balance</div></div></div>
      </div>

      <div className="student-card"><StudentSectionHeader title="Personal Information" />{infoGrid([['Name', info.name], ['Email', info.email], ['Mobile Number', info.mobile_no], ['Date of Birth', info.date_of_birth], ['Gender', info.gender], ['Qualification', info.qualification], ['Branch', info.branch], ['City', info.city]])}</div>
      <div className="student-card"><StudentSectionHeader title="Course and Batch Details" />{infoGrid([['Course Name', batch.course_name], ['Batch ID', batch.batch_id], ['Batch Start Date', batch.batch_start_date], ['Batch End Date', batch.batch_end_date], ['Trainer Name', batch.trainer_name], ['Completion Date', batch.completion_date || (report.is_completed ? '—' : 'In Progress')], ['Total Sessions Completed', `${batch.total_sessions_completed || 0} / ${batch.total_sessions || 0}`]])}</div>

      <div className="student-card">
        <StudentSectionHeader title="Session Completion Logsheet" count={sessions.length} />
        <div style={{ overflowX: 'auto' }}><table className="student-table"><thead><tr><th>#</th><th>Session</th><th>Trainer Completion</th><th>Student Completion</th></tr></thead><tbody>{sessions.length ? sessions.map(item => <tr key={`${item.session_number}-${item.title}`}><td>{item.session_number}</td><td><strong>{item.title}</strong>{item.topics && <div style={{ color: T.slate, fontSize: 11, marginTop: 3 }}>{item.topics}</div>}</td><td><StudentBadge text={item.trainer_completed ? 'Completed' : 'Not marked'} variant={item.trainer_completed ? 'success' : 'warning'} />{item.trainer_completed_at && <div style={{ color: T.slate, fontSize: 11, marginTop: 5 }}>{item.trainer_completed_at}</div>}</td><td><StudentBadge text={item.student_completed ? 'Completed' : 'Pending'} variant={item.student_completed ? 'success' : 'pending'} />{item.student_completed_at && <div style={{ color: T.slate, fontSize: 11, marginTop: 5 }}>{item.student_completed_at}</div>}</td></tr>) : <tr><td colSpan="4" style={{ textAlign: 'center', color: T.slate }}>No session history is available for this earlier completion.</td></tr>}</tbody></table></div>
      </div>

      <div className="student-card">
        <StudentSectionHeader title="Attendance Details" />
        <div className="student-stat-grid" style={{ padding: '20px 22px', marginBottom: 0, gridTemplateColumns: 'repeat(3, 1fr)' }}>
          <div><div className="student-stat-label">Days Marked</div><div style={{ fontWeight: 700, fontSize: 20 }}>{attendance.total_attendance || 0}</div></div>
          <div><div className="student-stat-label">Present</div><div style={{ fontWeight: 700, fontSize: 20, color: T.sage }}>{attendance.present_count || 0}</div></div>
          <div><div className="student-stat-label">Attendance</div><div style={{ fontWeight: 700, fontSize: 20 }}>{attendance.attendance_percentage || 0}%</div></div>
        </div>
        {attendance.records?.length > 0 && <div style={{ overflowX: 'auto', borderTop: `1px solid ${T.border}` }}><table className="student-table"><thead><tr><th>Date</th><th>Status</th></tr></thead><tbody>{attendance.records.map((item, index) => <tr key={`${item.date}-${index}`}><td>{item.date}</td><td><StudentBadge text={item.status || '—'} variant={String(item.status).toLowerCase() === 'present' ? 'success' : 'danger'} /></td></tr>)}</tbody></table></div>}
      </div>

      <div className="student-card"><StudentSectionHeader title="Learning Materials" count={materials.length} actions={mentorCounts('materials_assigned').length ? <span style={{ color: T.navy, fontSize: 14, fontWeight: 700 }}>Mentors: {mentorCounts('materials_assigned').join(' | ')}</span> : null} /><div style={{ overflowX: 'auto' }}><table className="student-table"><thead><tr><th>Material</th><th>Uploaded By</th><th>Assigned Date</th></tr></thead><tbody>{materials.length ? materials.map((item, index) => <tr key={`${item.title}-${index}`}><td><strong>{item.title}</strong></td><td>{item.uploaded_by || '—'}</td><td>{item.assigned_date || '—'}</td></tr>) : <tr><td colSpan="3" style={{ textAlign: 'center', color: T.slate }}>No material records found.</td></tr>}</tbody></table></div></div>

      <div className="student-row-grid-2">
        <div className="student-card"><StudentSectionHeader title="Quiz Report" count={quizzes.length} actions={mentorCounts('quizzes_assigned').length ? <span style={{ color: T.navy, fontSize: 14, fontWeight: 700 }}>Mentors: {mentorCounts('quizzes_assigned').join(' | ')}</span> : null} /><div style={{ overflowX: 'auto' }}><table className="student-table"><thead><tr><th>Quiz</th><th>Score</th><th>Result</th><th>Date</th></tr></thead><tbody>{quizzes.length ? quizzes.map((item, index) => <tr key={`${item.title}-${index}`}><td>{item.title}</td><td>{item.score}/{item.total_marks}</td><td>{item.percentage}%</td><td>{item.submitted_at}</td></tr>) : <tr><td colSpan="4" style={{ textAlign: 'center', color: T.slate }}>No quizzes attended.</td></tr>}</tbody></table></div></div>
        <div className="student-card"><StudentSectionHeader title="Test / Assessment Report" count={tests.length} actions={mentorCounts('tests_assigned').length ? <span style={{ color: T.navy, fontSize: 14, fontWeight: 700 }}>Mentors: {mentorCounts('tests_assigned').join(' | ')}</span> : null} /><div style={{ overflowX: 'auto' }}><table className="student-table"><thead><tr><th>Test</th><th>Score</th><th>Result</th><th>Date</th></tr></thead><tbody>{tests.length ? tests.map((item, index) => <tr key={`${item.title}-${index}`}><td>{item.title}</td><td>{item.score}/{item.total_marks}</td><td>{item.percentage}%</td><td>{item.submitted_at}</td></tr>) : <tr><td colSpan="4" style={{ textAlign: 'center', color: T.slate }}>No tests attended.</td></tr>}</tbody></table></div></div>
      </div>

      <div className="student-card"><StudentSectionHeader title="Fee Details" /><div className="student-stat-grid" style={{ padding: '20px 22px', marginBottom: 0, gridTemplateColumns: 'repeat(3, 1fr)' }}><div><div className="student-stat-label">Total Course Fee</div><div style={{ fontWeight: 700, fontSize: 20 }}>{fmtMoney(fees.total_course_fee)}</div></div><div><div className="student-stat-label">Amount Paid</div><div style={{ fontWeight: 700, fontSize: 20, color: T.sage }}>{fmtMoney(fees.amount_paid)}</div></div><div><div className="student-stat-label">Pending Balance</div><div style={{ fontWeight: 700, fontSize: 20, color: fees.pending_balance > 0 ? T.rose : T.sage }}>{fmtMoney(fees.pending_balance)}</div></div></div>{fees.payment_history?.length > 0 && <div style={{ overflowX: 'auto', borderTop: `1px solid ${T.border}` }}><table className="student-table"><thead><tr><th>Installment</th><th>Payment Date</th><th>Method</th><th>Amount Paid</th><th>Balance</th><th>Notes</th></tr></thead><tbody>{fees.payment_history.map((item, index) => <tr key={`${item.paid_at}-${index}`}><td>{item.installment_number || index + 1}</td><td>{item.paid_at}</td><td>{item.payment_mode}</td><td>{fmtMoney(item.amount)}</td><td style={{ fontWeight: 700, color: item.balance_after_payment > 0 ? T.rose : T.sage }}>{fmtMoney(item.balance_after_payment)}</td><td>{item.notes || '—'}</td></tr>)}</tbody></table></div>}</div>
    </div>
  )
}
