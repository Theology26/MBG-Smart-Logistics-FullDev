import sys

# Fix for Windows console Unicode issues
if sys.platform == "win32":
    import codecs
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.detach())

import torch
import torch.nn as nn
import torch.optim as optim
import torch.nn.functional as F
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
import os

# ============================================================================
# MBG SMART LOGISTICS -- A2C TRAINING SCRIPT (REINFORCEMENT LEARNING)
# ============================================================================

# Model Parameters (Must match app.py)
STATE_DIM = 12 
ACTION_DIM = 1  # Continuous score for epsilon-greedy selection

class PolicyNetwork(nn.Module):
    def __init__(self, state_dim, action_dim):
        super(PolicyNetwork, self).__init__()
        self.fc1 = nn.Linear(state_dim, 64)
        self.fc2 = nn.Linear(64, 64)
        self.actor = nn.Linear(64, action_dim)
        self.critic = nn.Linear(64, 1)

    def forward(self, x):
        x = F.relu(self.fc1(x))
        x = F.relu(self.fc2(x))
        policy = torch.sigmoid(self.actor(x))  # Priority score 0-1
        value = self.critic(x)
        return policy, value

def simulate_environment(action, episode):
    """Simplified Logistics Env: Reward efficiency and time window adherence"""
    # Action is the model's priority decision
    # Higher priority for schools with low time window = higher reward
    target_priority = 0.8 if episode > 200 else 0.4
    
    # Simulate a reward based on how close the action is to the 'optimal' priority
    reward = 1.0 - abs(action - target_priority)
    
    # Add some noise
    reward += np.random.normal(0, 0.05)
    
    return reward

def train():
    print("="*80)
    print("  TRAINING MBG SMART LOGISTICS ROUTING ENGINE (A2C)")
    print("  Target: Optimizing School Delivery Priority in Malang")
    print("="*80)
    
    model = PolicyNetwork(STATE_DIM, ACTION_DIM)
    optimizer = optim.Adam(model.parameters(), lr=1e-3)
    
    episodes = 500
    all_rewards = []
    
    for ep in range(episodes):
        # 1. Reset state (Mock school delivery status)
        state = torch.FloatTensor(np.random.rand(STATE_DIM))
        
        # 2. Actor-Critic Step
        policy, value = model(state)
        action = policy.item()
        
        # 3. Get Reward from environment
        reward = simulate_environment(action, ep)
        all_rewards.append(reward)
        
        # 4. Calculate Loss
        # Simple A2C loss approximation
        advantage = reward - value.item()
        actor_loss = -torch.log(policy) * advantage
        critic_loss = F.mse_loss(value, torch.tensor([reward]))
        
        loss = actor_loss + critic_loss
        
        # 5. Backprop
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        
        if ep % 50 == 0:
            print(f"  [Episode {ep:03d}/{episodes}] Avg Reward: {np.mean(all_rewards[-10:]):.4f}")

    # Save Model Weights
    torch.save(model.state_dict(), "a2c_model.pth")
    print("\n✅ Training Complete. Weights saved to: a2c_model.pth")
    
    # Visualization
    plt.figure(figsize=(10, 5))
    plt.plot(all_rewards, color='#8b5cf6', alpha=0.3)
    # Moving average
    ma = np.convolve(all_rewards, np.ones(20)/20, mode='valid')
    plt.plot(range(19, len(all_rewards)), ma, color='#4c1d95', linewidth=2, label='Learning Curve')
    plt.title('A2C Model Learning Progress (Malang Logistics Simulation)')
    plt.xlabel('Episode')
    plt.ylabel('Reward (Efficiency Score)')
    plt.grid(True, linestyle='--', alpha=0.5)
    plt.legend()
    (REPO_ROOT / 'documentation' / 'benchmark_results').mkdir(parents=True, exist_ok=True); plt.savefig(REPO_ROOT / 'documentation' / 'benchmark_results' / 'training_reward.png', dpi=300)
    print("Learning curve saved to: documentation/benchmark_results/training_reward.png")

if __name__ == "__main__":
    train()
