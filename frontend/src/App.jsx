
import React, { useEffect, useState, useRef } from "react";
import "./App.css";
import Auth from "./Auth";

const API = "https://multilingual-text-to-speech-3.onrender.com"; 

const languages = [
  { name: "English", code: "en-US" },
  { name: "Hindi", code: "hi-IN" },
  { name: "Gujarati", code: "gu-IN" },
  { name: "Marathi", code: "mr-IN" },
  { name: "Spanish", code: "es-ES" },
  { name: "French", code: "fr-FR" },
  { name: "German", code: "de-DE" },
  { name: "Telugu", code: "te-IN" },
];

function App() {
  const [username, setUsername] = useState("");
  const [checkingAuth, setCheckingAuth] = useState(true);

  const [text, setText] = useState("");
  const [language, setLanguage] = useState("en-US");
  const [voice, setVoice] = useState("female");
  const [rate, setRate] = useState(1);

  const [translatedText, setTranslatedText] = useState("");
  const [audioUrl, setAudioUrl] = useState("");
  const audioRef = useRef(null);
  const [history, setHistory] = useState([]);
  const [searchHistory, setSearchHistory] = useState("");
  const [filterLanguage, setFilterLanguage] = useState("all");

  const [darkMode, setDarkMode] = useState(true);
  const [loading, setLoading] = useState(false);
  const [translating, setTranslating] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [error, setError] = useState("");

  // Check whether the user is logged in
  useEffect(() => {
    const checkLogin = async () => {
      try {
        const response = await fetch(`${API}/api/me`, {
          credentials: "include",
        });

        const data = await response.json();

        if (data.logged_in) {
          setUsername(data.username);
          await loadHistory();
        }
      } catch (err) {
        console.error("Login check failed:", err);
      } finally {
        setCheckingAuth(false);
      }
    };

    checkLogin();
  }, []);

  // Load history from database
  const loadHistory = async () => {
    try {
      const response = await fetch(`${API}/api/history`, {
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error("Could not load speech history");
      }

      const data = await response.json();
      setHistory(data);
    } catch (err) {
      console.error(err);
    }
  };

  // Login success
  const handleLogin = async (name) => {
    setUsername(name);
    await loadHistory();
  };

  // Logout
  const handleLogout = async () => {
    try {
      const response = await fetch(`${API}/api/logout`, {
        method: "POST",
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error("Logout failed");
      }

      setUsername("");
      setHistory([]);
      setText("");
      setTranslatedText("");
      setError("");

      setAudioUrl((oldUrl) => {
        if (oldUrl) URL.revokeObjectURL(oldUrl);
        return "";
      });
    } catch (err) {
      setError(err.message);
    }
  };

  // Text input
  const handleTextChange = (value) => {
    setText(value.slice(0, 500));
    setTranslatedText("");
    setError("");
  };

  // Language selection
  const handleLanguageChange = (value) => {
    setLanguage(value);
    setTranslatedText("");
    setError("");
  };

  // Translation
  const translate = async () => {
    if (!text.trim()) {
      setError("Please enter some text first.");
      return;
    }

    setTranslating(true);
    setError("");

    try {
      const response = await fetch(`${API}/api/translate`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          text,
          language,
        }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Translation failed");
      }

      setTranslatedText(data.translated_text);
    } catch (err) {
      setError(err.message);
    } finally {
      setTranslating(false);
    }
  };

  // Save speech history in database
  const saveHistory = async () => {
    const entry = {
      text,
      language,
      voice,
      rate,
      date: new Date().toLocaleString(),
    };

    try {
      const response = await fetch(`${API}/api/history`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(entry),
      });

      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.error || "Could not save history");
      }

      await loadHistory();
    } catch (err) {
      console.error("History save failed:", err);
      setError("Speech generated, but history could not be saved.");
    }
  };

  // Generate speech
  const generateSpeech = async (
    speechText,
    speechLanguage,
    speechVoice,
    speechRate,
    isPreview = false
  ) => {
    if (!speechText.trim()) {
      setError("Please enter some text first.");
      return;
    }

    if (speechText.length > 500) {
      setError("Text cannot exceed 500 characters.");
      return;
     }

    setError("");

    try {
      const response = await fetch(`${API}/api/tts`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          text: speechText,
          language: speechLanguage,
          voice: speechVoice,
          rate: speechRate,
        }),
      });

      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.error || "Speech generation failed");
      }

      const blob = await response.blob();
      const newAudioUrl = URL.createObjectURL(blob);

      setAudioUrl((oldUrl) => {
        if (oldUrl) URL.revokeObjectURL(oldUrl);
        return newAudioUrl;
      });

      if (!isPreview) {
        await saveHistory();
      }
    } catch (err) {
      console.error("Speech generation error:", err);
       if (!navigator.onLine) {
         setError("No internet connection. Please check your network.");
       } else if (err.message?.includes("Failed to fetch")) {
         setError("Unable to connect to the server. Please try again.");
       } else if (err.message?.includes("translation")) {
         setError("Translation failed. Please try again.");
       } else {
         setError(
          err.message || "Something went wrong while generating speech."
        );
       }
    
    } finally {
      setLoading(false);
      setPreviewLoading(false);
    }
  };

  const handleGenerate = () => {
    generateSpeech(text, language, voice, rate);
  };

  // Voice preview
  const handleVoicePreview = () => {
    generateSpeech(
      "Hello! This is a sample of the selected voice.",
      language,
      voice,
      rate,
      true
    );
  };

  // Copy translation
  const copyTranslation = async () => {
    if (!translatedText) return;

    try {
      await navigator.clipboard.writeText(translatedText);
      alert("Translated text copied!");
    } catch {
      setError("Could not copy translated text.");
    }
  };

  // Download translation
  const downloadTranslation = () => {
    if (!translatedText) return;

    const blob = new Blob([translatedText], {
      type: "text/plain;charset=utf-8",
    });

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = "translated-text.txt";
    link.click();

    URL.revokeObjectURL(url);
  };

  // Download audio
  const downloadAudio = () => {
    if (!audioUrl) return;

    const link = document.createElement("a");
    link.href = audioUrl;
    link.download = "speech.mp3";
    link.click();
  };

  // Clear text
  const clearAll = () => {
    setText("");
    setTranslatedText("");
    setError("");

    setAudioUrl((oldUrl) => {
      if (oldUrl) URL.revokeObjectURL(oldUrl);
      return "";
    });
  };

  // Clear database history
  const clearHistory = async () => {
    if (!window.confirm("Are you sure you want to clear your speech history?")) {
      return;
    }

    try {
      const response = await fetch(`${API}/api/history`, {
        method: "DELETE",
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error("Could not clear history");
      }

      setHistory([]);
    } catch (err) {
      setError(err.message);
    }
  };

  // Reuse previous speech
  const useHistory = (item) => {
    setText(item.text);
    setLanguage(item.language);
    setVoice(item.voice);
    setRate(item.rate);
    setTranslatedText("");
    setError("");
  };

  const selectedLanguage =
    languages.find((item) => item.code === language)?.name || "English";

  // Loading screen
  if (checkingAuth) {
    return (
      <div className="app dark-theme">
        <div className="container">
          <h2>Loading VoiceCraft AI...</h2>
        </div>
      </div>
    );
  }

  // Login and registration screen
  if (!username) {
    return <Auth onLogin={handleLogin} />;
  }

  // Main application
  return (
    <div className={`app ${darkMode ? "dark-theme" : "light-theme"}`}>
      <div className="container">

        <header className="header">
          <div>
            <h1>VoiceCraft AI</h1>
            <p className="subtitle">
              Convert text into natural-sounding speech in 8 languages.
            </p>
            <p className="welcome-user">
              Welcome, {username}!
            </p>
          </div>

          <div className="header-buttons">
            <button
              className="theme-btn"
              onClick={() => setDarkMode(!darkMode)}
            >
              {darkMode ? "☀️ Light Mode" : "🌙 Dark Mode"}
            </button>

            <button className="logout-btn" onClick={handleLogout}>
              Logout
            </button>
          </div>
        </header>

        <main className="card">
          <h2>Text to Speech Converter</h2>

          <label htmlFor="speechText">
            Enter your English text
          </label>

          <textarea
            id="speechText"
            placeholder="Type something here..."
            value={text}
            onChange={(e) => handleTextChange(e.target.value)}
            maxLength={500}
          />

          <div className="counter">
            <span>{text.length}/500 characters</span>
            <span>
              {text.trim() ? text.trim().split(/\s+/).length : 0} words
            </span>
          </div>

          <div className="controls">
            <div>
              <label htmlFor="language">Select Language</label>

              <select
                id="language"
                value={language}
                onChange={(e) => handleLanguageChange(e.target.value)}
              >
                {languages.map((item) => (
                  <option key={item.code} value={item.code}>
                    {item.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="voice">Select Voice</label>

              <select
                id="voice"
                value={voice}
                onChange={(e) => setVoice(e.target.value)}
              >
                <option value="female">Female Voice</option>
                <option value="male">Male Voice</option>
              </select>
            </div>
          </div>

          <div className="rate-section">
            <label htmlFor="rate">
              Speaking Speed: {rate.toFixed(1)}x
            </label>

            <input
              id="rate"
              type="range"
              min="0.5"
              max="2"
              step="0.1"
              value={rate}
              onChange={(e) => setRate(Number(e.target.value))}
            />

            <div className="rate-labels">
              <span>Slow</span>
              <span>Normal</span>
              <span>Fast</span>
            </div>
          </div>

          <div className="button-group">
            <button
              className="translate-btn"
              onClick={translate}
              disabled={translating}
            >
              {translating ? "Translating..." : "🌐 Translate Text"}
            </button>

            <button
              className="generate-btn"
              onClick={handleGenerate}
              disabled={loading}
            >
              {loading ? "Generating..." : "🎙️ Generate Speech"}
            </button>

            <button
              className="preview-btn"
              onClick={handleVoicePreview}
              disabled={previewLoading}
            >
              {previewLoading ? "Preparing..." : "🔊 Preview Voice"}
            </button>

            <button className="clear-btn" onClick={clearAll}>
              Clear
            </button>
          </div>

          {error && <div className="error">{error}</div>}

          {translatedText && (
            <section className="translation-section">
              <h3>Translated Text - {selectedLanguage}</h3>

              <p>{translatedText}</p>

              <div className="button-group">
                <button className="copy-btn" onClick={copyTranslation}>
                  📋 Copy Translation
                </button>

                <button
                  className="download-btn"
                  onClick={downloadTranslation}
                >
                  📥 Download Text
                </button>
              </div>
            </section>
          )}

          {audioUrl && (
            <section className="audio-section">
              <h3>Generated Audio</h3>

              <audio controls src={audioUrl}> 
                Your browser does not support audio playback.
              </audio>
              <button className="download-btn" onClick={downloadAudio}>
                📥 Download MP3
              </button>
            </section>
          )}
        </main>

        <section className="history-section">
          <div className="history-header">
            <h2>🕘 Speech History</h2>

            {history.length > 0 && (
              <button
                className="clear-history-btn"
                onClick={clearHistory}
              >
                Clear History
              </button>
            )}
          </div>

          {history.length === 0 ? (
            <p className="empty-history">
              No speech history yet. Generate your first speech!
            </p>
          ) : (
                  
            <div className="history-list">
              {history.map((item) => (
                <div className="history-item" key={item.id}>
                  <p className="history-text">{item.text}</p>

                  <div className="history-details">
                    <span>
                      {languages.find(
                        (l) => l.code === item.language
                      )?.name || item.language}
                    </span>

                    <span>{item.voice} voice</span>
                    <span>{item.rate}x speed</span>
                  </div>

                  <p className="history-date">{item.date}</p>

                  <button
                    className="reuse-btn"
                    onClick={() => useHistory(item)}
                  >
                    Use Again
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        <footer className="footer">
          <p>VoiceCraft AI | Text-to-Speech Application</p>
          <p>Powered by Python, Flask, React and Edge TTS</p>
        </footer>

      </div>
    </div>
  );
}

export default App;
