"""
Configuration for Scoring & Selection Engine

All scoring weights, thresholds, and selection parameters are defined here.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ScoringWeights:
    """Weights for each scoring component (must sum to 1.0)."""
    
    regime_alignment: float = 0.25
    """Weight for regime alignment score."""
    
    risk_budget_fit: float = 0.20
    """Weight for risk budget fit score."""
    
    return_on_risk: float = 0.20
    """Weight for return on risk score."""
    
    diversification: float = 0.15
    """Weight for diversification score."""
    
    liquidity: float = 0.10
    """Weight for liquidity score."""
    
    base_score: float = 0.10
    """Base score weight (always 100 if strategy allowed)."""
    
    def validate(self) -> bool:
        """Validate weights sum to 1.0."""
        total = (
            self.regime_alignment +
            self.risk_budget_fit +
            self.return_on_risk +
            self.diversification +
            self.liquidity +
            self.base_score
        )
        return abs(total - 1.0) < 0.001


@dataclass(frozen=True)
class PenaltyConfig:
    """Configuration for scoring penalties."""
    
    # Event risk penalties
    event_elevated_penalty: float = 10.0
    """Penalty points for ELEVATED event risk."""
    
    event_avoid_penalty: float = 25.0
    """Penalty points for AVOID_SHORT_PREMIUM event risk."""
    
    # Concentration penalties
    underlying_warning_penalty: float = 15.0
    """Penalty if underlying concentration > warning threshold."""
    
    underlying_exceeded_penalty: float = 30.0
    """Penalty if underlying concentration > max threshold."""
    
    # Vega concentration
    vega_same_sign_penalty: float = 10.0
    """Penalty for adding same-sign vega to concentrated portfolio."""
    
    vega_concentration_threshold: float = 500.0
    """Dollar vega threshold for concentration warning."""
    
    # Missing data
    missing_liquidity_penalty: float = 10.0
    """Penalty when liquidity data is unavailable."""


@dataclass(frozen=True)
class ScoreThresholds:
    """Thresholds for score calculations."""
    
    # Return on risk thresholds
    excellent_ror: float = 1.0
    """Return on risk >= this gets 100 score."""
    
    good_ror: float = 0.5
    """Return on risk >= this gets 70 score."""
    
    minimum_ror: float = 0.2
    """Return on risk below this gets 0 score."""
    
    # Risk budget thresholds
    ideal_risk_utilization: float = 0.5
    """Using 50% of allowed risk is ideal."""
    
    # Liquidity thresholds
    excellent_spread_pct: float = 0.02
    """Bid-ask spread <= 2% gets 100 score."""
    
    acceptable_spread_pct: float = 0.10
    """Bid-ask spread <= 10% gets 50 score."""
    
    poor_spread_pct: float = 0.20
    """Bid-ask spread > 20% gets 0 score."""


@dataclass(frozen=True)
class SelectionConfig:
    """
    Complete configuration for Scoring & Selection Engine.
    
    Single source of truth for all selection parameters.
    """
    
    weights: ScoringWeights = ScoringWeights()
    penalties: PenaltyConfig = PenaltyConfig()
    thresholds: ScoreThresholds = ScoreThresholds()
    
    # Top N selection
    top_n: int = 3
    """Number of top recommendations to return."""
    
    min_score_threshold: float = 30.0
    """Minimum score to be included in recommendations."""
    
    # Include rejected in results
    include_rejected_in_results: bool = False
    """Whether to include sizing-rejected candidates in results."""


# Default configuration instance
DEFAULT_SELECTION_CONFIG = SelectionConfig()
