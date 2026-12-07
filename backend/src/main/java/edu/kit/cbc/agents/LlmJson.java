package edu.kit.cbc.agents;

/**
 * Helpers for reading JSON answers of LLMs, which are often wrapped in text or a markdown code fence.
 */
public final class LlmJson {

    private LlmJson() {
    }

    /**
     * Takes the outermost JSON object out of an LLM answer.
     *
     * @param answer the raw answer
     * @return the text from the first '{' to the last '}'
     * @throws IllegalArgumentException if the answer contains no JSON object
     */
    public static String extractObject(String answer) {
        if (answer == null) {
            throw new IllegalArgumentException("empty answer");
        }
        int start = answer.indexOf('{');
        int end = answer.lastIndexOf('}');
        if (start < 0 || end < start) {
            throw new IllegalArgumentException("no JSON object in answer");
        }
        return answer.substring(start, end + 1);
    }
}
