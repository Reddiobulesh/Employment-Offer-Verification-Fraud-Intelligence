import React from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import Header from './components/common/Header';
import Footer from './components/common/Footer';
import Home from './pages/Home';
import LiveAnalysis from './pages/LiveAnalysis';
import Results from './pages/Results';
import BatchResults from './pages/BatchResults';

export default function App() {
  return (
    <BrowserRouter>
      <div className="min-h-screen flex flex-col bg-obsidian text-slate-100">
        <Header />
        <main className="flex-1">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/analyze/:scanId" element={<LiveAnalysis />} />
            <Route path="/results/:scanId" element={<Results />} />
            <Route path="/compare/:batchId" element={<BatchResults />} />
          </Routes>
        </main>
        <Footer />
      </div>
    </BrowserRouter>
  );
}
