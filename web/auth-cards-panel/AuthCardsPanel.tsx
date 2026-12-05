import React, { useState } from "react";
import { sanitizeMarkdownPreview } from "./markdownPreviewSanitizer";
import "./auth-cards-panel.css";

export interface AuthCardConfig {
  id: "oidc" | "ldaps" | "webauthn" | "local-admin";
  title: string;
  enabled: boolean;
  descriptionHtml: string;
  rpId?: string;
}

export interface AuthCardsPanelProps {
  theme?: "light" | "dark";
  initialCards: AuthCardConfig[];
  onSaveOrder?: (cards: AuthCardConfig[]) => void;
}

export function AuthCardsPanel({
  theme = "light",
  initialCards,
  onSaveOrder,
}: AuthCardsPanelProps) {
  const [cards, setCards] = useState<AuthCardConfig[]>(initialCards);

  const moveCard = (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= cards.length) {
      return;
    }
    const next = [...cards];
    const [moved] = next.splice(index, 1);
    next.splice(target, 0, moved);
    setCards(next);
    if (onSaveOrder) {
      onSaveOrder(next);
    }
  };

  return (
    <section className="auth-cards-panel" data-theme={theme} aria-label="Authentication Cards">
      <div className="lockout-guard-banner" role="status">
        <span className="lockout-guard-icon" aria-hidden="true">!</span>
        <span className="lockout-guard-text">
          Lockout Guard Active: At least 1 AAL2 Passkey or Local Admin card must remain enabled
        </span>
      </div>

      <header className="auth-panel-header">
        <h2 className="auth-panel-title">Admin Multi-Card Authentication</h2>
        <span className="auth-panel-subtitle">Order determines login card priority</span>
      </header>

      <div className="auth-cards-grid">
        {cards.map((card, index) => (
          <article key={card.id} className="auth-card">
            <div className="auth-card-top">
              <div className="auth-card-heading">
                <h3 className="auth-card-title">{card.title}</h3>
                {card.id === "webauthn" && (
                  <span className="rpid-verification-pill">
                    rp.id: {card.rpId || "k.hackedyour.info"}
                  </span>
                )}
              </div>
              <div className="auth-card-controls">
                <button
                  type="button"
                  className="reorder-icon-btn"
                  aria-label={`Move ${card.title} up`}
                  onClick={() => moveCard(index, -1)}
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M8 4l4 5H4l4-5z" fill="currentColor" />
                  </svg>
                </button>
                <button
                  type="button"
                  className="reorder-icon-btn"
                  aria-label={`Move ${card.title} down`}
                  onClick={() => moveCard(index, 1)}
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M8 12L4 7h8l-4 5z" fill="currentColor" />
                  </svg>
                </button>
              </div>
            </div>

            <div
              className="auth-card-preview"
              dangerouslySetInnerHTML={{
                __html: sanitizeMarkdownPreview(card.descriptionHtml),
              }}
            />

            <div className="auth-card-footer">
              <span className={`card-status-badge ${card.enabled ? "is-enabled" : "is-disabled"}`}>
                {card.enabled ? "Enabled" : "Disabled"}
              </span>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
