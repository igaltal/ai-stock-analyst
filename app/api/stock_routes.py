import logging
import traceback

from flask import Blueprint, request, jsonify, current_app
from app.models.stock_analyzer import StockAnalyzer

logger = logging.getLogger(__name__)

bp = Blueprint('stock', __name__, url_prefix='/api/stock')


@bp.route('/analyze', methods=['POST'])
def analyze_stock():
    """Analyze a stock based on its ticker symbol."""
    try:
        data = request.get_json()

        if not data or 'ticker' not in data:
            return jsonify({'error': 'No ticker symbol provided'}), 400

        ticker = data['ticker'].upper()

        analyzer = StockAnalyzer(
            news_api_key=current_app.config['NEWS_API_KEY'],
            openai_api_key=current_app.config['OPENAI_API_KEY'],
            alpha_vantage_api_key=current_app.config['ALPHA_VANTAGE_API_KEY'],
        )

        result = analyzer.analyze(ticker)
        return jsonify(result)

    except Exception as exc:
        logger.error("Error analyzing stock: %s\n%s", exc, traceback.format_exc())
        return jsonify({'error': str(exc)}), 500 