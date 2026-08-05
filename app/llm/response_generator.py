"""Generate AssistantResponse from validated execution results."""

from __future__ import annotations

import logging

from app.domain import ConversationState, PolicyChunk
from app.llm.base import AssistantResponse, LLMClient
from app.llm.exceptions import LLMError
from app.llm.prompt_builder import PromptBuilder
from app.orchestration import ExecutionResult, Intent

logger = logging.getLogger(__name__)


class ResponseGenerator:
    """Convert ExecutionResult into an AssistantResponse using an LLM client."""

    def __init__(self, prompt_builder: PromptBuilder, llm_client: LLMClient) -> None:
        self._prompt_builder = prompt_builder
        self._llm_client = llm_client

    def generate(
        self,
        *,
        execution_result: ExecutionResult,
        conversation_state: ConversationState,
    ) -> AssistantResponse:
        policy_chunks = extract_policy_chunks(execution_result)
        if execution_result.detected_intent == Intent.UNKNOWN:
            return AssistantResponse(
                message="I am not sure what you need yet. Please ask about an order, return, exchange, refund, shipping issue, cancellation, or policy question.",
                citations=(),
                escalation_required=False,
            )
        if execution_result.missing_information:
            return AssistantResponse(
                message=_missing_information_message(execution_result),
                citations=(),
                escalation_required=False,
            )
        if execution_result.detected_intent == Intent.ORDER_LOOKUP:
            return AssistantResponse(
                message=_order_lookup_fallback(execution_result, conversation_state),
                citations=(),
                escalation_required=execution_result.escalation_required,
            )
        if execution_result.detected_intent == Intent.ESCALATION:
            return AssistantResponse(
                message=_escalation_fallback(execution_result, conversation_state),
                citations=(),
                escalation_required=True,
            )
        if execution_result.business_decision is not None:
            return AssistantResponse(
                message=_fallback_message(execution_result, conversation_state),
                citations=tuple(dict.fromkeys(chunk.section_id for chunk in policy_chunks)),
                escalation_required=execution_result.escalation_required,
            )
        prompt = self._prompt_builder.build(
            conversation_state=conversation_state,
            execution_result=execution_result,
            policy_chunks=policy_chunks,
        )
        try:
            message = self._llm_client.generate(prompt)
            logger.info("[LLM] AssistantResponse generated")
            logger.debug("[LLM] LLM response=%s", message)
        except Exception as exc:
            logger.error("[LLM] Fallback response generated error=%s", exc)
            message = _fallback_message(execution_result, conversation_state)
            logger.debug("[LLM] Fallback response=%s", message)
        citations = tuple(dict.fromkeys(chunk.section_id for chunk in policy_chunks))
        return AssistantResponse(
            message=message,
            citations=citations,
            escalation_required=execution_result.escalation_required,
        )


def extract_policy_chunks(execution_result: ExecutionResult) -> tuple[PolicyChunk, ...]:
    chunks: list[PolicyChunk] = []
    for result in execution_result.tool_results:
        raw_chunks = result.data.get("policy_chunks")
        if isinstance(raw_chunks, list):
            for raw_chunk in raw_chunks:
                if isinstance(raw_chunk, PolicyChunk):
                    chunks.append(raw_chunk)
                elif isinstance(raw_chunk, dict):
                    try:
                        chunks.append(PolicyChunk.model_validate(raw_chunk))
                    except Exception:
                        continue
    return tuple(chunks)


def _fallback_message(execution_result: ExecutionResult, conversation_state: ConversationState | None = None) -> str:
    if execution_result.missing_information:
        return f"I need more information before I can help: {', '.join(execution_result.missing_information)}."
    if _has_failed_lookup_order(execution_result):
        return "I could not find that order. Please check the order ID and try again."
    if execution_result.business_decision is not None:
        decision = execution_result.business_decision
        order_id = _business_order_id(execution_result)
        subject = f"order {order_id}" if order_id else "this order"
        if decision.requires_human or decision.decision == "ESCALATE":
            if "damaged, defective, or wrong item" in decision.reason.lower():
                return (
                    f"I am escalating {subject} to a human support agent. "
                    "Please report the damaged, defective, or wrong item within 48 hours of delivery and provide photographs."
                )
            return f"I need to hand {subject} to a human support agent. {decision.reason}"
        if decision.decision == "RETURN_DENIED":
            return f"No. {decision.reason}"
        if execution_result.detected_intent == Intent.REFUND:
            return f"For {subject}, {_lower_first(decision.reason)}"
        if decision.decision == "RETURN_ALLOWED":
            return f"Yes. {_sentence_subject(subject)} is eligible. {decision.reason}"
        if decision.decision == "EXCHANGE_ONLY":
            return f"{_sentence_subject(subject)} is eligible for exchange only. {decision.reason}"
        return decision.reason
    if execution_result.detected_intent == Intent.ORDER_LOOKUP:
        return _order_lookup_fallback(execution_result, None)
    if execution_result.detected_intent == Intent.POLICY:
        return _policy_fallback(execution_result, conversation_state)
    if execution_result.detected_intent == Intent.ESCALATION:
        return _escalation_fallback(execution_result, conversation_state)
    if execution_result.validation_errors:
        return "I could not complete this safely because validation failed."
    if execution_result.escalation_required:
        return "This needs a human support agent."
    return "I processed your request, but I could not generate a full response right now."


def _missing_information_message(execution_result: ExecutionResult) -> str:
    if "order_id" in execution_result.missing_information:
        return "Please share the Trendly order ID so I can help with this request."
    return f"I need more information before I can help: {', '.join(execution_result.missing_information)}."


def _order_lookup_fallback(execution_result: ExecutionResult, conversation_state: ConversationState | None) -> str:
    order = _first_order(execution_result)
    if order is None:
        for result in execution_result.tool_results:
            if result.tool_name == "lookup_order" and result.error:
                return "I could not find that order. Please check the order ID and try again."
        return "I could not find structured order details for this request."
    order_id = order.get("order_id", "this order")
    status = str(order.get("status", "unknown")).replace("_", " ")
    expected_delivery = order.get("expected_delivery")
    delivered_at = order.get("delivered_at")
    carrier = order.get("carrier")
    tracking_number = order.get("tracking_number")
    current_question = _last_user_message(conversation_state)
    if current_question and "courier" in current_question:
        if carrier:
            return f"The courier for order {order_id} is {carrier}."
        return f"I do not have courier information for order {order_id}."
    if current_question and "tracking number" in current_question:
        if tracking_number:
            return f"The tracking number for order {order_id} is {tracking_number}."
        return f"I do not have a tracking number for order {order_id}."
    if current_question and "expected delivery" in current_question:
        if expected_delivery:
            return f"The expected delivery date for order {order_id} is {expected_delivery}."
        return f"I do not have an expected delivery date for order {order_id}."
    if current_question and "arrive" in current_question:
        if expected_delivery:
            return f"Order {order_id} is expected to arrive by {expected_delivery}."
        return f"I do not have an expected arrival date for order {order_id}."
    if delivered_at:
        return f"Order {order_id} is delivered. It was delivered at {delivered_at}."
    backorder_message = _backorder_message(order)
    if expected_delivery and carrier and tracking_number:
        message = (
            f"Order {order_id} is currently {status}. Expected delivery is {expected_delivery}. "
            f"Carrier: {carrier}. Tracking number: {tracking_number}."
        )
        if backorder_message:
            return f"{message} {backorder_message}"
        return message
    if expected_delivery:
        return f"Order {order_id} is currently {status}. Expected delivery is {expected_delivery}."
    return f"Order {order_id} is currently {status}."


def _policy_fallback(execution_result: ExecutionResult, conversation_state: ConversationState | None) -> str:
    chunks = extract_policy_chunks(execution_result)
    if not chunks:
        return "I could not retrieve policy evidence for this question."
    current_question = _last_user_message(conversation_state) or ""
    if _mentions_shipping_fee_refund(current_question):
        return "The original 99 shipping fee is refunded only when the return is due to a Trendly error, such as a wrong, damaged, or defective item. It is not refunded for change-of-mind returns."
    if _mentions_shipping_charges(current_question):
        return "Standard shipping is free on orders of 1,499 and above. Orders below 1,499 have a flat 99 shipping fee. Express shipping is 199 flat and is unavailable for cash-on-delivery orders."
    if "express delivery" in current_question or "express shipping" in current_question or "cod express" in current_question or "cash on delivery express" in current_question:
        return "Express shipping is available for a flat 199 fee, but it is unavailable for cash-on-delivery orders."
    if _mentions_failed_pickup(current_question):
        return "After 2 failed pickup attempts, the return is closed and must be re-raised if the original 30-day return window has not expired."
    if _mentions_pickup_policy(current_question):
        return "Free reverse pickup is available on serviceable pincodes. The customer schedules a pickup window, and the carrier attempts pickup up to 2 times. If the pincode is non-serviceable, the customer self-ships to the Trendly warehouse and can be reimbursed up to 150 in courier costs against a receipt."
    if "pickup attempt" in current_question or "pickup attempts" in current_question:
        return "For return pickup, the carrier attempts pickup up to 2 times."
    if "self ship" in current_question or "self-ship" in current_question or "self shipping" in current_question:
        return "For non-serviceable pincodes, the customer self-ships to the Trendly warehouse and is reimbursed up to 150 in courier costs against a receipt."
    if "courier charge" in current_question or "courier charges" in current_question or "courier reimbursement" in current_question or "courier reimbursed" in current_question or "courier cost" in current_question or "courier costs" in current_question:
        return "For self-shipped returns from non-serviceable pincodes, Trendly reimburses courier costs up to 150 against a receipt."
    if "pincode" in current_question or "pin code" in current_question or "non-serviceable" in current_question or "non serviceable" in current_question or "pickup unavailable" in current_question:
        return "If pickup is unavailable or the pincode is non-serviceable, the customer self-ships to the Trendly warehouse and is reimbursed up to 150 in courier costs against a receipt."
    if "exchange" in current_question:
        return (
            "Trendly offers size exchanges only within the same 30-day window as returns. "
            "One exchange is allowed per item; a second exchange requires human approval. "
            "If the requested size is unavailable, the exchange converts to a refund."
        )
    if "final sale" in current_question:
        return "Final sale items are eligible for size exchange only. They are not eligible for refunds or store credit, and the 30-day window still applies."
    if "footwear" in current_question:
        return "Footwear is returnable, but it must be returned in the original shoe box. Returns without the box incur a 300 deduction."
    if "beauty" in current_question:
        return "No. Beauty and fragrance products are non-returnable and non-exchangeable for hygiene and safety reasons."
    if "lost" in current_question or "lost parcel" in current_question:
        return "Lost parcels are handled as lost-parcel claims, not returns. A human support agent resolves them within 5 business days by replacement or full refund at the customer's choice."
    if "cod" in current_question or "cash-on-delivery" in current_question or "cash on delivery" in current_question:
        return "Cash-on-delivery refunds are handled by bank transfer or store credit. Bank details must be collected by a human agent over a secure link, never in chat."
    if "address" in current_question:
        return "Delivery addresses can be changed only before dispatch. After dispatch, the customer must refuse delivery and reorder."
    if "return window" in current_question or "how long" in current_question:
        return "The return window is 30 calendar days from the delivery date, not the order date."
    if "return policy" in current_question or "return" in current_question:
        return (
            "Items may be returned within 30 calendar days of delivery if they are unworn, unwashed, "
            "and have original tags and packaging. Non-returnable categories, final sale rules, footwear box rules, "
            "and cancelled-order limits still apply."
        )
    snippets = []
    for chunk in chunks[:2]:
        content = " ".join(chunk.content.split())
        snippets.append(f"{chunk.heading}: {content}")
    return " ".join(snippets)


def _escalation_fallback(execution_result: ExecutionResult, conversation_state: ConversationState | None) -> str:
    current_question = _last_user_message(conversation_state) or ""
    if any(term in current_question for term in ("discount", "coupon", "goodwill", "price reduction", "manual price")):
        return "I cannot offer discounts, coupons, goodwill credits, waivers, or manual price reductions that are not defined in Trendly policy."
    return "I will hand this to a human support agent with the available conversation context."


def _first_order(execution_result: ExecutionResult) -> dict[str, object] | None:
    for result in execution_result.tool_results:
        raw_order = result.data.get("order")
        if isinstance(raw_order, dict):
            return raw_order
    return None


def _backorder_message(order: dict[str, object]) -> str | None:
    raw_items = order.get("items")
    if not isinstance(raw_items, list):
        return None
    messages: list[str] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        if item.get("shipped") is False and item.get("backorder_eta"):
            name = item.get("name", "Remaining item")
            messages.append(f"Remaining item {name} is expected on {item['backorder_eta']}.")
    return " ".join(messages) if messages else None


def _business_order_id(execution_result: ExecutionResult) -> str | None:
    order = _first_order(execution_result)
    if order is None:
        return None
    order_id = order.get("order_id")
    return order_id if isinstance(order_id, str) else None


def _lower_first(text: str) -> str:
    if not text:
        return text
    return f"{text[0].lower()}{text[1:]}"


def _sentence_subject(subject: str) -> str:
    if subject.startswith("order "):
        return f"Order {subject.removeprefix('order ')}"
    return subject.capitalize()


def _has_failed_lookup_order(execution_result: ExecutionResult) -> bool:
    for result in execution_result.tool_results:
        if result.tool_name == "lookup_order" and not result.success:
            return True
    return False


def _last_user_message(conversation_state: ConversationState | None) -> str | None:
    if conversation_state is None:
        return None
    for message in reversed(conversation_state.history):
        if isinstance(message, dict) and message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, str):
                return content.lower()
    return None


def _mentions_shipping_fee_refund(question: str) -> bool:
    return (
        ("shipping fee" in question or "shipping fees" in question or "delivery fee" in question or "delivery charge" in question)
        and ("refund" in question or "refunded" in question or "return" in question)
    )


def _mentions_shipping_charges(question: str) -> bool:
    return any(
        term in question
        for term in (
            "shipping charge",
            "shipping charges",
            "shipping fee",
            "shipping fees",
            "shipping cost",
            "delivery charge",
            "delivery fee",
            "standard shipping",
            "free shipping",
        )
    )


def _mentions_failed_pickup(question: str) -> bool:
    return any(
        term in question
        for term in (
            "pickup fails",
            "pickup failed",
            "failed pickup",
            "after 2 pickup",
            "after two pickup",
        )
    )


def _mentions_pickup_policy(question: str) -> bool:
    return any(term in question for term in ("pickup policy", "return pickup", "reverse pickup", "pickup window"))
