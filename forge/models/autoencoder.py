import torch
import torch.nn as nn
import torch.nn.functional as F
from typing import Tuple


class NetworkAnomalyAutoencoder(nn.Module):
    def __init__(self, input_dim=32):
        super(NetworkAnomalyAutoencoder, self).__init__()
        self.encoder = nn.Sequential(
            nn.Linear(input_dim, 16),
            nn.BatchNorm1d(16),
            nn.ReLU(),
            nn.Linear(16, 8),
            nn.ReLU(),
            nn.Linear(8, 4),
            nn.ReLU()
        )
        self.decoder = nn.Sequential(
            nn.Linear(4, 8),
            nn.ReLU(),
            nn.Linear(8, 16),
            nn.ReLU(),
            nn.Linear(16, input_dim),
            nn.Sigmoid()
        )

    def forward(self, x):
        encoded = self.encoder(x)
        decoded = self.decoder(encoded)
        mse = torch.mean((x - decoded) ** 2, dim=1, keepdim=True)
        score = torch.clamp(mse * 10.0, 0.0, 1.0)
        return score

    def reconstruct(self, x):
        return self.decoder(self.encoder(x))


class DisentangledPhysicsBetaVAE(nn.Module):
    """Package B4: Disentangled Physics beta-VAE (default beta=4.0)."""

    def __init__(self, input_dim: int = 32, hidden_dim: int = 64, latent_dim: int = 8, beta: float = 4.0):
        super().__init__()
        if beta < 0.0:
            raise ValueError("beta must be non-negative.")
        self.input_dim = int(input_dim)
        self.latent_dim = int(latent_dim)
        self.beta = float(beta)

        self.enc_backbone = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.GELU(),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
        )
        mid = hidden_dim // 2
        self.fc_mu = nn.Linear(mid, latent_dim)
        self.fc_logvar = nn.Linear(mid, latent_dim)

        self.decoder = nn.Sequential(
            nn.Linear(latent_dim, mid),
            nn.GELU(),
            nn.Linear(mid, hidden_dim),
            nn.GELU(),
            nn.Linear(hidden_dim, input_dim),
        )

    def encode(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        h = self.enc_backbone(x)
        mu = self.fc_mu(h)
        logvar = torch.clamp(self.fc_logvar(h), -10.0, 10.0)
        return mu, logvar

    def reparameterize(self, mu: torch.Tensor, logvar: torch.Tensor) -> torch.Tensor:
        if not self.training:
            return mu
        std = torch.exp(0.5 * logvar)
        eps = torch.randn_like(std)
        return mu + eps * std

    def decode(self, z: torch.Tensor) -> torch.Tensor:
        return self.decoder(z)

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        mu, logvar = self.encode(x)
        z = self.reparameterize(mu, logvar)
        recon = self.decode(z)
        return recon, mu, logvar

    def compute_elbo_loss(self, x: torch.Tensor, beta: float | None = None) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        recon, mu, logvar = self.forward(x)
        recon_loss = F.mse_loss(recon, x, reduction="mean")
        kl_loss = -0.5 * torch.mean(1.0 + logvar - mu.pow(2) - logvar.exp())
        b = self.beta if beta is None else float(beta)
        total_loss = recon_loss + b * kl_loss
        return total_loss, recon_loss, kl_loss

    @torch.no_grad()
    def anomaly_score(self, x: torch.Tensor) -> torch.Tensor:
        recon, mu, logvar = self.forward(x)
        recon_err = torch.mean((x - recon) ** 2, dim=-1, keepdim=True)
        kl_term = -0.5 * torch.mean(1.0 + logvar - mu.pow(2) - logvar.exp(), dim=-1, keepdim=True)
        return recon_err + 0.05 * torch.clamp(kl_term, min=0.0)