Feature: Settling a property claim
  The claims team's own words, run as tests. Each scenario is a rule a claims handler
  would recognise, and runs through the real application service and adapters.

  Background:
    Given policy "POL-1" runs from 2026-01-01 to 2027-01-01
    And it covers "water" up to 10000.00 CAD with a deductible of 500.00 CAD

  @R-12 @R-19 @R-21
  Scenario: A covered loss is paid less the deductible
    When the holder files a "water_damage" claim for 3000.00 CAD on 2026-06-01
    And an adjuster assesses it
    Then the claim is approved for 2500.00 CAD
    And payout schedules 2500.00 CAD

  @R-12
  Scenario: Payment is capped at the policy limit
    When the holder files a "water_damage" claim for 25000.00 CAD on 2026-06-01
    And an adjuster assesses it
    Then the claim is approved for 9500.00 CAD

  @R-10 @R-11 @R-13 @R-21
  Scenario Outline: Claims that are not paid say why
    When the holder files a "<loss>" claim for <amount> CAD on <date>
    And an adjuster assesses it
    Then the claim is rejected because "<reason>"
    And no payout is scheduled

    Examples:
      | loss         | amount  | date       | reason                                   |
      | theft        | 3000.00 | 2026-06-01 | loss type not covered by the policy      |
      | water_damage | 500.00  | 2026-06-01 | loss does not exceed the deductible      |
      | water_damage | 3000.00 | 2027-01-01 | policy not in force on the incident date |

  @R-04 @R-10
  Scenario: A loss after cancellation is not covered
    Given the policy was cancelled on 2026-05-01
    When the holder files a "water_damage" claim for 3000.00 CAD on 2026-05-01
    And an adjuster assesses it
    Then the claim is rejected because "policy not in force on the incident date"
