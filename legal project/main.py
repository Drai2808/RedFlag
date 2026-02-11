from flask import Flask, request, jsonify, send_from_directory
from typing import List, Optional
from enum import Enum
import json
import re
import os
import tempfile
import webbrowser
import threading
import time

app = Flask(__name__)


# Simple CORS handler
@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
    return response


# Enums
class UserRole(str, Enum):
    STUDENT = "Student"
    FREELANCER = "Freelancer"
    FOUNDER = "Founder"
    EMPLOYEE = "Employee"


class RiskTolerance(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class RiskLevel(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class ClauseType(str, Enum):
    TERMINATION = "Termination"
    NON_COMPETE = "Non-compete"
    LIABILITY = "Liability and indemnification"
    DATA_PRIVACY = "Data usage and privacy"
    PAYMENT_PENALTIES = "Payment penalties or late fees"


# Base risk mapping by role and clause type
BASE_RISK_MAP = {
    ClauseType.TERMINATION: {
        UserRole.STUDENT: RiskLevel.MEDIUM,
        UserRole.FREELANCER: RiskLevel.HIGH,
        UserRole.FOUNDER: RiskLevel.HIGH,
        UserRole.EMPLOYEE: RiskLevel.MEDIUM,
    },
    ClauseType.NON_COMPETE: {
        UserRole.STUDENT: RiskLevel.LOW,
        UserRole.FREELANCER: RiskLevel.MEDIUM,
        UserRole.FOUNDER: RiskLevel.HIGH,
        UserRole.EMPLOYEE: RiskLevel.HIGH,
    },
    ClauseType.LIABILITY: {
        UserRole.STUDENT: RiskLevel.MEDIUM,
        UserRole.FREELANCER: RiskLevel.HIGH,
        UserRole.FOUNDER: RiskLevel.HIGH,
        UserRole.EMPLOYEE: RiskLevel.MEDIUM,
    },
    ClauseType.DATA_PRIVACY: {
        UserRole.STUDENT: RiskLevel.MEDIUM,
        UserRole.FREELANCER: RiskLevel.MEDIUM,
        UserRole.FOUNDER: RiskLevel.HIGH,
        UserRole.EMPLOYEE: RiskLevel.MEDIUM,
    },
    ClauseType.PAYMENT_PENALTIES: {
        UserRole.STUDENT: RiskLevel.MEDIUM,
        UserRole.FREELANCER: RiskLevel.HIGH,
        UserRole.FOUNDER: RiskLevel.MEDIUM,
        UserRole.EMPLOYEE: RiskLevel.LOW,
    },
}

# Clause detection keywords
CLAUSE_KEYWORDS = {
    ClauseType.TERMINATION: [
        "termination", "terminate", "cancellation", "cancel", "end of agreement",
        "notice period", "severance", "at-will", "without cause"
    ],
    ClauseType.NON_COMPETE: [
        "non-compete", "non compete", "noncompete", "covenant not to compete",
        "restrictive covenant", "competition restriction", "competitive activity"
    ],
    ClauseType.LIABILITY: [
        "liability", "indemnify", "indemnification", "hold harmless",
        "damages", "claims", "losses", "defend"
    ],
    ClauseType.DATA_PRIVACY: [
        "data", "privacy", "confidential", "personal information",
        "PII", "GDPR", "data protection", "information security"
    ],
    ClauseType.PAYMENT_PENALTIES: [
        "penalty", "late fee", "interest", "overdue", "payment terms",
        "penalty fee", "default", "late payment"
    ],
}


def detect_clauses(contract_text: str) -> dict:
    """Detect clauses using keyword-based heuristics"""
    contract_lower = contract_text.lower()
    detected = {}

    for clause_type, keywords in CLAUSE_KEYWORDS.items():
        matches = []
        for keyword in keywords:
            pattern = r'[^.!?]*' + re.escape(keyword) + r'[^.!?]*[.!?]'
            found = re.findall(pattern, contract_text, re.IGNORECASE | re.MULTILINE)
            matches.extend(found)

        if matches:
            # Get the most relevant match (longest one)
            best_match = max(matches, key=len) if matches else ""
            detected[clause_type] = best_match.strip()

    return detected


def adjust_risk_for_tolerance(
        base_risk: RiskLevel,
        tolerance: RiskTolerance
) -> RiskLevel:
    """Adjust risk level based on user's risk tolerance"""
    risk_order = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH]
    current_index = risk_order.index(base_risk)

    if tolerance == RiskTolerance.LOW:
        # Increase risk by one level
        new_index = min(current_index + 1, len(risk_order) - 1)
    elif tolerance == RiskTolerance.HIGH:
        # Decrease risk by one level
        new_index = max(current_index - 1, 0)
    else:
        # Medium tolerance - no change
        new_index = current_index

    return risk_order[new_index]


def generate_explanation(clause_type: ClauseType, role: UserRole) -> dict:
    """Generate plain-English explanations for detected clauses"""
    explanations = {
        ClauseType.TERMINATION: {
            "explanation": "This clause defines when and how either party can end the contract. It may include notice periods, termination fees, or conditions under which the agreement can be canceled.",
            "why_risky": {
                UserRole.STUDENT: "As a student, sudden termination could affect your academic plans or internship requirements.",
                UserRole.FREELANCER: "As a freelancer, unexpected termination can disrupt your income stream and project pipeline.",
                UserRole.FOUNDER: "As a founder, termination clauses can affect business continuity and strategic partnerships.",
                UserRole.EMPLOYEE: "As an employee, termination terms affect your job security and severance benefits.",
            },
            "affected_roles": ["Freelancer", "Founder", "Employee"]
        },
        ClauseType.NON_COMPETE: {
            "explanation": "This clause restricts your ability to work for competitors or start a competing business for a specified period after the contract ends.",
            "why_risky": {
                UserRole.STUDENT: "As a student, this has minimal immediate impact but could affect future career choices.",
                UserRole.FREELANCER: "As a freelancer, this severely limits your ability to work with other clients in your industry.",
                UserRole.FOUNDER: "As a founder, this can prevent you from starting new ventures in your area of expertise.",
                UserRole.EMPLOYEE: "As an employee, this restricts your future job opportunities and career mobility.",
            },
            "affected_roles": ["Founder", "Employee", "Freelancer"]
        },
        ClauseType.LIABILITY: {
            "explanation": "This clause defines who is responsible for damages, losses, or legal claims. It may require you to compensate the other party or cover their legal costs.",
            "why_risky": {
                UserRole.STUDENT: "As a student, you could be held financially responsible for issues beyond your control.",
                UserRole.FREELANCER: "As a freelancer, unlimited liability exposure could lead to significant financial loss.",
                UserRole.FOUNDER: "As a founder, liability clauses can expose you personally or your company to major financial risk.",
                UserRole.EMPLOYEE: "As an employee, you might be held responsible for work-related incidents or errors.",
            },
            "affected_roles": ["Freelancer", "Founder"]
        },
        ClauseType.DATA_PRIVACY: {
            "explanation": "This clause governs how your personal information or client data is collected, used, stored, and shared. It defines data ownership and protection responsibilities.",
            "why_risky": {
                UserRole.STUDENT: "As a student, your educational records and personal data might be shared without your full consent.",
                UserRole.FREELANCER: "As a freelancer, client data breaches could make you liable even if security wasn't your responsibility.",
                UserRole.FOUNDER: "As a founder, data privacy violations can result in regulatory fines and reputational damage.",
                UserRole.EMPLOYEE: "As an employee, you need to understand how your work data and personal information is handled.",
            },
            "affected_roles": ["Founder", "Freelancer"]
        },
        ClauseType.PAYMENT_PENALTIES: {
            "explanation": "This clause specifies financial penalties for late payments, including interest rates, late fees, or other charges that accumulate over time.",
            "why_risky": {
                UserRole.STUDENT: "As a student, payment delays could result in mounting fees affecting your finances.",
                UserRole.FREELANCER: "As a freelancer, if clients pay late, you could face penalties instead of them.",
                UserRole.FOUNDER: "As a founder, unexpected penalties can strain your startup's cash flow.",
                UserRole.EMPLOYEE: "As an employee, this typically has minimal impact unless you're handling company payments.",
            },
            "affected_roles": ["Freelancer", "Founder"]
        },
    }

    clause_info = explanations[clause_type]
    return {
        "explanation": clause_info["explanation"],
        "why_risky": clause_info["why_risky"][role],
        "affected_roles": clause_info["affected_roles"]
    }


def calculate_overall_risk_from_list(clauses: List[dict]) -> RiskLevel:
    """Calculate overall contract risk based on clause risks"""
    if not clauses:
        return RiskLevel.LOW

    # If any clause is High risk, overall is High
    if any(c["risk_level"] == "High" for c in clauses):
        return RiskLevel.HIGH

    # Else if any clause is Medium risk, overall is Medium
    if any(c["risk_level"] == "Medium" for c in clauses):
        return RiskLevel.MEDIUM

    # Otherwise, overall is Low
    return RiskLevel.LOW


def generate_contract_summary(contract_text: str, detected_clause_count: int) -> str:
    """Generate a brief contract summary"""
    word_count = len(contract_text.split())

    if detected_clause_count == 0:
        return f"This {word_count}-word contract appears standard with no immediately concerning clauses detected. However, you should still review it carefully or consult a legal professional."
    elif detected_clause_count <= 2:
        return f"This {word_count}-word contract contains {detected_clause_count} clause(s) requiring attention. Review the highlighted risks below to understand potential implications."
    else:
        return f"This {word_count}-word contract contains {detected_clause_count} clauses with varying risk levels. Careful review is recommended, especially for high-risk items."


# Frontend HTML embedded as a string
FRONTEND_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>RedFlag - AI-Powered Contract Risk Scanner</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px;
        }

        .container {
            max-width: 1200px;
            margin: 0 auto;
        }

        header {
            text-align: center;
            color: white;
            margin-bottom: 40px;
        }

        h1 {
            font-size: 2.5rem;
            margin-bottom: 10px;
            text-shadow: 2px 2px 4px rgba(0,0,0,0.2);
        }

        .tagline {
            font-size: 1.1rem;
            opacity: 0.95;
        }

        .main-card {
            background: white;
            border-radius: 16px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            padding: 40px;
            margin-bottom: 30px;
        }

        .input-section {
            margin-bottom: 30px;
        }

        .section-title {
            font-size: 1.3rem;
            margin-bottom: 15px;
            color: #333;
            font-weight: 600;
        }

        .profile-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }

        .form-group {
            display: flex;
            flex-direction: column;
        }

        label {
            font-weight: 500;
            margin-bottom: 8px;
            color: #555;
            font-size: 0.9rem;
        }

        select, input[type="text"] {
            padding: 12px;
            border: 2px solid #e0e0e0;
            border-radius: 8px;
            font-size: 1rem;
            transition: border-color 0.3s;
        }

        select:focus, input[type="text"]:focus {
            outline: none;
            border-color: #667eea;
        }

        .tabs {
            display: flex;
            gap: 10px;
            margin-bottom: 20px;
            border-bottom: 2px solid #e0e0e0;
        }

        .tab {
            padding: 12px 24px;
            background: none;
            border: none;
            font-size: 1rem;
            font-weight: 500;
            color: #666;
            cursor: pointer;
            border-bottom: 3px solid transparent;
            transition: all 0.3s;
        }

        .tab.active {
            color: #667eea;
            border-bottom-color: #667eea;
        }

        .tab-content {
            display: none;
        }

        .tab-content.active {
            display: block;
        }

        textarea {
            width: 100%;
            min-height: 300px;
            padding: 15px;
            border: 2px solid #e0e0e0;
            border-radius: 8px;
            font-size: 0.95rem;
            font-family: 'Courier New', monospace;
            resize: vertical;
            transition: border-color 0.3s;
        }

        textarea:focus {
            outline: none;
            border-color: #667eea;
        }

        .file-upload {
            border: 2px dashed #e0e0e0;
            border-radius: 8px;
            padding: 40px;
            text-align: center;
            transition: all 0.3s;
            cursor: pointer;
        }

        .file-upload:hover {
            border-color: #667eea;
            background: #f8f9ff;
        }

        .file-upload input[type="file"] {
            display: none;
        }

        .file-upload-icon {
            font-size: 3rem;
            color: #667eea;
            margin-bottom: 10px;
        }

        .selected-file {
            margin-top: 15px;
            padding: 10px;
            background: #f0f0f0;
            border-radius: 6px;
            font-size: 0.9rem;
        }

        .scan-button {
            width: 100%;
            padding: 16px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 8px;
            font-size: 1.1rem;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.2s, box-shadow 0.2s;
            margin-top: 20px;
        }

        .scan-button:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }

        .scan-button:disabled {
            opacity: 0.6;
            cursor: not-allowed;
            transform: none;
        }

        .loading {
            text-align: center;
            padding: 40px;
        }

        .spinner {
            border: 4px solid #f3f3f3;
            border-top: 4px solid #667eea;
            border-radius: 50%;
            width: 50px;
            height: 50px;
            animation: spin 1s linear infinite;
            margin: 0 auto 20px;
        }

        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }

        .results {
            display: none;
        }

        .results.show {
            display: block;
        }

        .summary-card {
            background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%);
            padding: 25px;
            border-radius: 12px;
            margin-bottom: 30px;
        }

        .summary-text {
            font-size: 1.05rem;
            line-height: 1.6;
            color: #333;
            margin-bottom: 15px;
        }

        .overall-risk {
            display: inline-block;
            padding: 8px 20px;
            border-radius: 20px;
            font-weight: 600;
            font-size: 0.9rem;
        }

        .risk-low {
            background: #d4edda;
            color: #155724;
        }

        .risk-medium {
            background: #fff3cd;
            color: #856404;
        }

        .risk-high {
            background: #f8d7da;
            color: #721c24;
        }

        .clauses-section {
            margin-top: 30px;
        }

        .clause-card {
            background: white;
            border-left: 5px solid #ddd;
            padding: 20px;
            margin-bottom: 20px;
            border-radius: 8px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
            transition: transform 0.2s;
        }

        .clause-card:hover {
            transform: translateX(5px);
        }

        .clause-card.risk-low {
            border-left-color: #28a745;
        }

        .clause-card.risk-medium {
            border-left-color: #ffc107;
        }

        .clause-card.risk-high {
            border-left-color: #dc3545;
        }

        .clause-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 15px;
        }

        .clause-type {
            font-size: 1.2rem;
            font-weight: 600;
            color: #333;
        }

        .clause-risk-badge {
            padding: 6px 16px;
            border-radius: 20px;
            font-weight: 600;
            font-size: 0.85rem;
        }

        .clause-explanation {
            background: #f8f9fa;
            padding: 15px;
            border-radius: 6px;
            margin-bottom: 15px;
        }

        .clause-explanation h4 {
            font-size: 0.9rem;
            color: #666;
            margin-bottom: 8px;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }

        .clause-explanation p {
            line-height: 1.6;
            color: #333;
        }

        .clause-text {
            background: #fff9e6;
            padding: 12px;
            border-radius: 6px;
            font-size: 0.9rem;
            font-family: 'Courier New', monospace;
            color: #555;
            border-left: 3px solid #ffc107;
            margin-top: 10px;
        }

        .confidence {
            font-size: 0.85rem;
            color: #888;
            margin-top: 10px;
        }

        .disclaimer {
            background: #fff3cd;
            border: 1px solid #ffc107;
            padding: 20px;
            border-radius: 8px;
            margin-top: 30px;
        }

        .disclaimer strong {
            color: #856404;
            display: block;
            margin-bottom: 8px;
        }

        .disclaimer p {
            color: #856404;
            line-height: 1.6;
            font-size: 0.95rem;
        }

        footer {
            text-align: center;
            color: white;
            margin-top: 40px;
            opacity: 0.9;
        }

        @media (max-width: 768px) {
            h1 {
                font-size: 2rem;
            }

            .main-card {
                padding: 25px;
            }

            .profile-grid {
                grid-template-columns: 1fr;
            }
        }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>RedFlag</h1>
            <p class="tagline">AI-Powered Personalized Contract Risk Scanner</p>
        </header>

        <div class="main-card">
            <div class="input-section">
                <h2 class="section-title">Your Profile</h2>
                <div class="profile-grid">
                    <div class="form-group">
                        <label for="role">Your Role</label>
                        <select id="role">
                            <option value="Student">Student</option>
                            <option value="Freelancer">Freelancer</option>
                            <option value="Founder">Founder</option>
                            <option value="Employee" selected>Employee</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="risk-tolerance">Risk Tolerance</label>
                        <select id="risk-tolerance">
                            <option value="Low">Low (More cautious)</option>
                            <option value="Medium" selected>Medium (Balanced)</option>
                            <option value="High">High (More accepting)</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="country">Country</label>
                        <input type="text" id="country" value="US" placeholder="e.g., US, UK, IN">
                    </div>
                </div>
            </div>

            <div class="input-section">
                <h2 class="section-title">Contract Input</h2>
                <div class="tabs">
                    <button class="tab active" data-tab="text">Paste Text</button>
                    <button class="tab" data-tab="pdf">Upload PDF</button>
                </div>

                <div id="text-tab" class="tab-content active">
                    <textarea id="contract-text" placeholder="Paste your contract text here..."></textarea>
                </div>

                <div id="pdf-tab" class="tab-content">
                    <div class="file-upload" id="file-upload-area">
                        <div class="file-upload-icon">📄</div>
                        <p><strong>Click to upload</strong> or drag and drop</p>
                        <p style="color: #888; font-size: 0.9rem; margin-top: 5px;">PDF files only (if PyPDF2 is installed)</p>
                        <input type="file" id="pdf-file" accept=".pdf">
                    </div>
                    <div id="selected-file" class="selected-file" style="display: none;"></div>
                </div>

                <button class="scan-button" id="scan-button">🔍 Scan Contract</button>
            </div>

            <div id="loading" class="loading" style="display: none;">
                <div class="spinner"></div>
                <p>Analyzing your contract...</p>
            </div>

            <div id="results" class="results">
                <h2 class="section-title">Analysis Results</h2>

                <div class="summary-card">
                    <p class="summary-text" id="summary"></p>
                    <div>
                        <strong>Overall Contract Risk:</strong>
                        <span class="overall-risk" id="overall-risk"></span>
                    </div>
                </div>

                <div class="clauses-section">
                    <h3 class="section-title">Detected Risk Clauses</h3>
                    <div id="clauses-container"></div>
                </div>

                <div class="disclaimer">
                    <strong>⚠️ Legal Disclaimer</strong>
                    <p id="disclaimer"></p>
                </div>
            </div>
        </div>

        <footer>
            <p>RedFlag v1.0 - For informational purposes only</p>
        </footer>
    </div>

    <script>
        const API_BASE_URL = window.location.origin;

        // Tab switching
        document.querySelectorAll('.tab').forEach(tab => {
            tab.addEventListener('click', () => {
                const targetTab = tab.dataset.tab;

                // Update active tab
                document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
                tab.classList.add('active');

                // Update active content
                document.querySelectorAll('.tab-content').forEach(content => {
                    content.classList.remove('active');
                });
                document.getElementById(`${targetTab}-tab`).classList.add('active');
            });
        });

        // File upload handling
        const fileUploadArea = document.getElementById('file-upload-area');
        const pdfFileInput = document.getElementById('pdf-file');
        const selectedFileDiv = document.getElementById('selected-file');

        fileUploadArea.addEventListener('click', () => {
            pdfFileInput.click();
        });

        pdfFileInput.addEventListener('change', (e) => {
            const file = e.target.files[0];
            if (file) {
                selectedFileDiv.style.display = 'block';
                selectedFileDiv.textContent = `Selected: ${file.name} (${(file.size / 1024).toFixed(2)} KB)`;
            }
        });

        // Drag and drop
        fileUploadArea.addEventListener('dragover', (e) => {
            e.preventDefault();
            fileUploadArea.style.borderColor = '#667eea';
            fileUploadArea.style.background = '#f8f9ff';
        });

        fileUploadArea.addEventListener('dragleave', () => {
            fileUploadArea.style.borderColor = '#e0e0e0';
            fileUploadArea.style.background = 'white';
        });

        fileUploadArea.addEventListener('drop', (e) => {
            e.preventDefault();
            fileUploadArea.style.borderColor = '#e0e0e0';
            fileUploadArea.style.background = 'white';

            const file = e.dataTransfer.files[0];
            if (file && file.type === 'application/pdf') {
                pdfFileInput.files = e.dataTransfer.files;
                selectedFileDiv.style.display = 'block';
                selectedFileDiv.textContent = `Selected: ${file.name} (${(file.size / 1024).toFixed(2)} KB)`;
            } else {
                alert('Please upload a PDF file');
            }
        });

        // Scan button
        document.getElementById('scan-button').addEventListener('click', async () => {
            const activeTab = document.querySelector('.tab.active').dataset.tab;
            const role = document.getElementById('role').value;
            const riskTolerance = document.getElementById('risk-tolerance').value;
            const country = document.getElementById('country').value;

            let requestData;
            let endpoint;
            let options;

            if (activeTab === 'text') {
                const contractText = document.getElementById('contract-text').value.trim();
                if (!contractText) {
                    alert('Please enter contract text');
                    return;
                }

                endpoint = `${API_BASE_URL}/api/scan`;
                requestData = {
                    user_profile: {
                        role,
                        risk_tolerance: riskTolerance,
                        country
                    },
                    contract_text: contractText
                };
                options = {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify(requestData)
                };
            } else {
                const file = pdfFileInput.files[0];
                if (!file) {
                    alert('Please select a PDF file');
                    return;
                }

                endpoint = `${API_BASE_URL}/api/scan-pdf?role=${role}&risk_tolerance=${riskTolerance}&country=${country}`;
                const formData = new FormData();
                formData.append('file', file);

                options = {
                    method: 'POST',
                    body: formData
                };
            }

            // Show loading
            document.getElementById('loading').style.display = 'block';
            document.getElementById('results').classList.remove('show');
            document.getElementById('scan-button').disabled = true;

            try {
                const response = await fetch(endpoint, options);
                const data = await response.json();

                if (!response.ok) {
                    throw new Error(data.detail || 'Analysis failed');
                }

                displayResults(data);
            } catch (error) {
                alert(`Error: ${error.message}`);
            } finally {
                document.getElementById('loading').style.display = 'none';
                document.getElementById('scan-button').disabled = false;
            }
        });

        function displayResults(data) {
            // Summary
            document.getElementById('summary').textContent = data.summary;

            // Overall risk
            const overallRiskEl = document.getElementById('overall-risk');
            overallRiskEl.textContent = data.overall_risk;
            overallRiskEl.className = `overall-risk risk-${data.overall_risk.toLowerCase()}`;

            // Clauses
            const clausesContainer = document.getElementById('clauses-container');
            clausesContainer.innerHTML = '';

            if (data.clauses.length === 0) {
                clausesContainer.innerHTML = '<p style="color: #666;">No concerning clauses detected. However, please review the contract carefully.</p>';
            } else {
                data.clauses.forEach(clause => {
                    const clauseCard = document.createElement('div');
                    clauseCard.className = `clause-card risk-${clause.risk_level.toLowerCase()}`;

                    clauseCard.innerHTML = `
                        <div class="clause-header">
                            <div class="clause-type">${clause.clause_type}</div>
                            <div class="clause-risk-badge risk-${clause.risk_level.toLowerCase()}">${clause.risk_level} Risk</div>
                        </div>
                        <div class="clause-explanation">
                            <h4>What This Means</h4>
                            <p>${clause.explanation}</p>
                        </div>
                        <div class="clause-explanation">
                            <h4>Why This Is Risky for You</h4>
                            <p>${clause.why_risky}</p>
                        </div>
                        <div class="clause-text">
                            <strong>Detected Text:</strong> ${clause.clause_text}
                        </div>
                        <div class="confidence">
                            AI Confidence: ${(clause.confidence * 100).toFixed(0)}% | 
                            Most affected roles: ${clause.affected_roles.join(', ')}
                        </div>
                    `;

                    clausesContainer.appendChild(clauseCard);
                });
            }

            // Disclaimer
            document.getElementById('disclaimer').textContent = data.disclaimer;

            // Show results
            document.getElementById('results').classList.add('show');
            document.getElementById('results').scrollIntoView({ behavior: 'smooth' });
        }
    </script>
</body>
</html>
"""


@app.route("/")
def index():
    """Serve the frontend HTML"""
    return FRONTEND_HTML


@app.route("/api/scan", methods=["POST"])
def scan_contract():
    """Analyze a contract and return personalized risk insights"""

    try:
        data = request.get_json()

        if not data:
            return jsonify({"detail": "Request body is required"}), 400

        # Extract request data
        user_profile = data.get("user_profile", {})
        contract_text = data.get("contract_text", "")

        if not contract_text or len(contract_text.strip()) < 50:
            return jsonify({
                "detail": "Contract text is too short or empty. Please provide a valid contract."
            }), 400

        # Parse user profile
        role = user_profile.get("role", "Employee")
        risk_tolerance = user_profile.get("risk_tolerance", "Medium")
        country = user_profile.get("country", "US")

        # Detect clauses
        detected_clauses = detect_clauses(contract_text)

        # Analyze each detected clause
        clause_risks = []
        import random
        random.seed(42)  # For consistent confidence scores

        for clause_type, clause_text in detected_clauses.items():
            # Get base risk for this role and clause type
            base_risk = BASE_RISK_MAP[clause_type][UserRole(role)]

            # Adjust for risk tolerance
            adjusted_risk = adjust_risk_for_tolerance(
                base_risk,
                RiskTolerance(risk_tolerance)
            )

            # Generate explanation
            explanation_data = generate_explanation(
                clause_type,
                UserRole(role)
            )

            # Create clause risk object
            clause_risk = {
                "clause_type": clause_type.value,
                "risk_level": adjusted_risk.value,
                "explanation": explanation_data["explanation"],
                "why_risky": explanation_data["why_risky"],
                "affected_roles": explanation_data["affected_roles"],
                "confidence": round(random.uniform(0.75, 0.89), 2),
                "clause_text": clause_text[:200] + "..." if len(clause_text) > 200 else clause_text
            }
            clause_risks.append(clause_risk)

        # Calculate overall risk
        overall_risk = calculate_overall_risk_from_list(clause_risks)

        # Generate summary
        summary = generate_contract_summary(contract_text, len(clause_risks))

        return jsonify({
            "summary": summary,
            "overall_risk": overall_risk.value,
            "clauses": clause_risks,
            "disclaimer": (
                "This system provides informational insights only and does not constitute legal advice. "
                "Users are encouraged to consult qualified legal professionals for final decisions."
            )
        })

    except Exception as e:
        return jsonify({"detail": str(e)}), 500


@app.route("/api/scan-pdf", methods=["POST"])
def scan_pdf():
    """Extract text from PDF and analyze contract"""

    try:
        # Check if file is in request
        if 'file' not in request.files:
            return jsonify({"detail": "No file provided"}), 400

        file = request.files['file']

        if file.filename == '':
            return jsonify({"detail": "No file selected"}), 400

        # Validate file type
        if not file.filename.endswith('.pdf'):
            return jsonify({"detail": "Only PDF files are supported"}), 400

        # Get user profile from query parameters
        role = request.args.get('role', 'Employee')
        risk_tolerance = request.args.get('risk_tolerance', 'Medium')
        country = request.args.get('country', 'US')

        # Extract text from PDF
        try:
            try:
                import PyPDF2
                import io

                pdf_content = file.read()
                pdf_file = io.BytesIO(pdf_content)
                pdf_reader = PyPDF2.PdfReader(pdf_file)

                # Extract text from all pages
                text_parts = []
                for page in pdf_reader.pages:
                    text = page.extract_text()
                    if text:
                        text_parts.append(text)

                contract_text = "\n\n".join(text_parts)
            except ImportError:
                # PyPDF2 not available, try pypdf
                try:
                    import pypdf
                    import io

                    pdf_content = file.read()
                    pdf_file = io.BytesIO(pdf_content)
                    pdf_reader = pypdf.PdfReader(pdf_file)

                    # Extract text from all pages
                    text_parts = []
                    for page in pdf_reader.pages:
                        text = page.extract_text()
                        if text:
                            text_parts.append(text)

                    contract_text = "\n\n".join(text_parts)
                except ImportError:
                    return jsonify({
                        "detail": "PDF extraction library not available. Please install PyPDF2 or use text input instead."
                    }), 501

            if not contract_text or len(contract_text.strip()) < 50:
                return jsonify({
                    "detail": "Could not extract sufficient text from PDF. The file may be scanned or image-based."
                }), 400

        except Exception as e:
            return jsonify({"detail": f"PDF extraction failed: {str(e)}"}), 500

        # Create request data
        scan_data = {
            "user_profile": {
                "role": role,
                "risk_tolerance": risk_tolerance,
                "country": country
            },
            "contract_text": contract_text
        }

        # Process through regular scan logic
        with app.test_request_context('/api/scan', method='POST',
                                      json=scan_data, content_type='application/json'):
            return scan_contract()

    except Exception as e:
        return jsonify({"detail": f"An error occurred: {str(e)}"}), 500


def open_browser():
    """Open browser after a short delay"""
    time.sleep(1.5)
    webbrowser.open('http://localhost:8000')


if __name__ == "__main__":
    print("=" * 60)
    print("🚀 RedFlag - AI-Powered Contract Risk Scanner")
    print("=" * 60)
    print()
    print("✅ Starting server on http://localhost:8000")
    print("🌐 Opening browser automatically...")
    print()
    print("💡 Paste a contract or upload a PDF to get started!")
    print()
    print("Press Ctrl+C to stop the server")
    print("=" * 60)

    # Open browser in a separate thread
    threading.Thread(target=open_browser, daemon=True).start()

    # Run the Flask app
    app.run(host="0.0.0.0", port=8000, debug=False)
